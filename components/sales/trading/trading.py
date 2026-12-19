"""ERP-011: configure native trading documents in the current authenticated site.

Internal library only: the trusted host supplies its request-bound engine module.
No RPC registration, role selection, site switching, commits or financial arithmetic.
Each operation writes at most one document using normal native permission and validation hooks.
ERP-028 S1: create calls are keyed; a repeat returns the existing record, a differing one is refused.
"""
from decimal import Decimal
import re
from unicodedata import category


class TradingError(ValueError):
    """Stable i18n key; the platform renders it using strings.json."""

    def __init__(self, key, *, reason=None):
        """Keep the renderable key separate from safe, non-customer diagnostic codes."""
        super().__init__(key)
        self.reason = reason


def _text(value):
    """Accept bounded Arabic/English record names as data, excluding control characters."""
    if (not isinstance(value, str) or not value or value != value.strip()
            or len(value) > 140 or any(category(c).startswith('C') for c in value)):
        raise TradingError('TRD-TEXT')
    return value


# Keyed create limits (ERP-028 S1, review item 28). 15 significant digits is what a native float
# holds exactly. The stored decimal places of each field are UNVERIFIED, set in S8: the doctype
# JSON is not in this repo, and the engine's schema "precision" helpers describe change-engine
# columns, not these native fields. Until S8 each bound equals the old input limit (9), so it
# adds no refusal beyond the 15-digit rule; S8 only edits these numbers.
_MAX_SIGNIFICANT = 15
_RATE_DECIMALS = 9      # Item Price.price_list_rate, UNVERIFIED (S8)
_QTY_DECIMALS = 9       # Pricing Rule.min_qty, UNVERIFIED (S8)
_DISCOUNT_DECIMALS = 9  # Pricing Rule.discount_percentage, UNVERIFIED (S8)


def _number(value, *, percent=False, zero=False, decimals=None):
    """Validate an explicit decimal without float conversion, rounding or money maths.

    decimals (keyed creates) also refuses, as outside_allowed_range, more than 15 significant
    digits or more decimal places than the field's stored precision, so a native store cannot
    round the value.
    """
    pattern = r'[0-9]{1,12}(\.[0-9]+)?' if decimals is not None else r'[0-9]{1,12}(\.[0-9]{1,9})?'
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        raise TradingError('TRD-NUMBER', reason='expected_decimal_string')
    if decimals is not None:
        whole, _, fraction = value.partition('.')
        if len((whole + fraction).lstrip('0')) > _MAX_SIGNIFICANT or len(fraction) > decimals:
            raise TradingError('TRD-NUMBER', reason='outside_allowed_range')
    number = Decimal(value)
    if number < 0 or (number == 0 and not zero) or (percent and number > 100):
        raise TradingError('TRD-NUMBER', reason='outside_allowed_range')
    return value


def _same(stored, expected):
    """Compare a stored native value with the intended one; equality only, no arithmetic."""
    if expected is None:
        return not stored  # unset native fields read back as None, '' or 0
    if callable(expected):
        return expected(stored) is True  # a check on the stored value; anything else refuses
    if isinstance(expected, Decimal):
        try:
            return Decimal(str(stored)) == expected  # native floats: 12.5 equals '12.50'
        except ArithmeticError:
            return False
    return stored == expected


_CREDIT_ROLES = frozenset({'Credit Controller', 'Accounts Manager', 'System Manager'})
# Pricing Rule fields that narrow or change a rule; the pack leaves all of them empty (native
# default empty or 0), so a match with any of them set is not the pack's rule and is refused.
_RULE_EMPTY = (
    'applicable_for', 'customer', 'customer_group', 'territory', 'sales_partner', 'campaign',
    'supplier', 'supplier_group', 'max_qty', 'min_amt', 'max_amt', 'warehouse', 'condition',
    'valid_upto', 'apply_rule_on_other', 'other_item_code', 'other_item_group', 'other_brand',
    'margin_rate_or_amount', 'apply_multiple_pricing_rules', 'mixed_conditions', 'is_cumulative',
    'coupon_code_based', 'validate_applied_rule', 'promotional_scheme', 'promotional_scheme_id',
    'priority', 'has_priority')


class TradingPack:
    """Bind to a trusted engine request; all reads and writes retain caller permissions.

    Callers own the surrounding transaction and existing approval/audit boundary. This
    library neither accepts a tenant/actor/role from input nor grants their permissions.
    Do not expose engine injection to RPC or invoke this with a privileged service user.
    """

    def __init__(self, engine):
        self.engine = engine
        self.site = engine.local.site
        self.user = engine.session.user
        self._context()

    def _context(self):
        if (not self.site or not self.user or self.user == 'Guest'
                or self.engine.local.site != self.site or self.engine.session.user != self.user):
            raise TradingError('TRD-CONTEXT')

    def _require_credit_role(self):
        """Require a current credit-management role; fail closed on role-store errors."""
        self._context()
        try:
            roles = self.engine.get_roles(self.user)
        except Exception:
            # Role-store failures must neither grant access nor leak engine details.
            raise TradingError('TRD-ROLE') from None
        self._context()
        if (not isinstance(roles, (list, tuple, set, frozenset))
                or not any(isinstance(role, str) and role in _CREDIT_ROLES for role in roles)):
            raise TradingError('TRD-ROLE')

    def _doc(self, doctype, name, action='read'):
        self._context()
        doc = self.engine.get_doc(doctype, _text(name))
        doc.check_permission(action)
        return doc

    def _fields(self, doc, names, *, write=True, doctype=None):
        # Native save may silently restore hidden fields; refuse instead of reporting success.
        meta = self.engine.get_meta(doctype) if doctype else None
        for name in names:
            df = meta.get_field(name) if meta else None
            for action in (('read', 'write') if write else ('read',)):
                if not doc.has_permlevel_access_to(name, df=df, permission_type=action):
                    raise TradingError('TRD-FIELD')

    def _save(self, doc, *, create=False):
        self._context()
        doc.check_permission('create' if create else 'write')
        if not create:
            return doc.save().name
        try:
            return doc.insert().name
        except self.engine.DuplicateEntryError:
            if doc.doctype != 'Price List':
                raise  # only the Price List name is a key this pack holds; others pass unchanged
            # The unique name is held by a record this caller cannot list: refuse, nothing written.
            raise TradingError('TRD-CONFLICT') from None

    def _existing(self, doctype, filters, expected):
        """Return the one readable record with this key and these values, or None if absent.

        The lookup keeps caller permissions, so records the caller cannot read look absent
        (README known limit). Two matches or a differing match refuse without a write; the
        conflict rule is refuse, pending the ERP-028 S2 ADR.
        """
        self._context()
        rows = self.engine.get_list(doctype, filters=filters, fields=['name'], limit_page_length=2)
        if not rows:
            return None
        if len(rows) > 1:
            raise TradingError('TRD-CONFLICT')
        doc = self._doc(doctype, rows[0].get('name'))
        self._fields(doc, expected, write=False)
        if not all(_same(doc.get(field), value) for field, value in expected.items()):
            raise TradingError('TRD-CONFLICT')
        return doc.name

    def _create(self, doctype, values, key, expected, *, children=()):
        """Create keyed; a repeat needs the same create and field rights as the first call."""
        doc = self.engine.new_doc(doctype)
        self._fields(doc, values)
        for child_doctype, child_fields in children:
            self._fields(doc, child_fields, doctype=child_doctype)
        doc.update(values)
        doc.check_permission('create')
        existing = self._existing(doctype, key, expected)
        return existing if existing is not None else self._save(doc, create=True)

    def _started(self, stored):
        """A start date matches only if empty or not after the engine's today (site timezone)."""
        if not stored:
            return True
        utils = self.engine.utils
        try:
            return utils.getdate(stored) <= utils.getdate(utils.today())
        except Exception:
            return False  # an unreadable stored date refuses (fail closed)

    def _price_list(self, name):
        settings = self._doc('Selling Settings', 'Selling Settings')
        doc = self._doc('Price List', name)
        if (settings.get('editable_price_list_rate') != 0
                or doc.get('selling') != 1 or doc.get('enabled') != 1):
            raise TradingError('TRD-PRICE')
        return doc

    def enforce_price_lists(self):
        """Disable manual list-rate editing; preserve every other selling setting."""
        doc = self._doc('Selling Settings', 'Selling Settings', 'write')
        self._fields(doc, ['editable_price_list_rate'])
        doc.set('editable_price_list_rate', 0)
        return self._save(doc)

    def create_price_list(self, name, currency):
        """Create a selling-only list keyed by its native name, or return the same one."""
        self._doc('Currency', currency)
        # Native creation can set the default list; require permission for that setting too.
        settings = self._doc('Selling Settings', 'Selling Settings', 'write')
        self._fields(settings, ['selling_price_list'])
        values = dict(price_list_name=_text(name), currency=currency, selling=1, buying=0, enabled=1)
        return self._create('Price List', values, [['price_list_name', '=', name]], values)

    def create_item_price(self, price_list, item, uom, rate):
        """Create one explicit list price keyed by list, item and UOM, or return the same one."""
        rate = _number(rate, decimals=_RATE_DECIMALS)
        price = self._price_list(price_list)
        self._doc('Item', item)
        self._doc('UOM', uom)
        # valid_from is not part of the key: it defaults to the insert date natively.
        key = [['price_list', '=', price_list], ['item_code', '=', item], ['uom', '=', uom]] + [
            [field, 'is', 'not set'] for field in ('customer', 'supplier', 'batch_no')]
        return self._create('Item Price', dict(
            price_list=price_list, item_code=item, uom=uom,
            currency=price.get('currency'), price_list_rate=rate), key, dict(
            price_list=price_list, item_code=item, uom=uom, customer=None, supplier=None,
            batch_no=None, currency=price.get('currency'), price_list_rate=Decimal(rate),
            valid_from=self._started, valid_upto=None, packing_unit=None))

    def create_volume_discount(self, title, company, price_list, item, min_qty, discount):
        """Create a company/item/list scoped quantity discount with no executable condition."""
        min_qty, discount = _number(min_qty, decimals=_QTY_DECIMALS), _number(
            discount, percent=True, decimals=_DISCOUNT_DECIMALS)
        if Decimal(discount) >= 100:
            raise TradingError('TRD-NUMBER', reason='outside_allowed_range')
        company_doc = self._doc('Company', company)
        price = self._price_list(price_list)
        self._doc('Item', item)
        if price.get('currency') != company_doc.get('default_currency'):
            raise TradingError('TRD-CURRENCY')
        # One Item Code selling rule per company, list and item, enabled or not (a disabled match
        # refuses, never re-enables): overlap precedence is not certified. Rules for all lists
        # or for item groups or brands are not looked up.
        title = _text(title)
        key = [['company', '=', company], ['for_price_list', '=', price_list],
               ['apply_on', '=', 'Item Code'], ['selling', '=', 1],
               ['Pricing Rule Item Code', 'item_code', '=', item]]
        return self._create('Pricing Rule', dict(
            title=title, company=company, currency=price.get('currency'),
            for_price_list=price_list, apply_on='Item Code', items=[{'item_code': item}],
            selling=1, buying=0, disable=0, price_or_product_discount='Price',
            rate_or_discount='Discount Percentage', min_qty=min_qty, discount_percentage=discount),
            key, dict(dict.fromkeys(_RULE_EMPTY), title=title, company=company,
                      for_price_list=price_list, apply_on='Item Code', selling=1, disable=0,
                      currency=price.get('currency'), buying=0,
                      price_or_product_discount='Price', rate_or_discount='Discount Percentage',
                      min_qty=Decimal(min_qty), discount_percentage=Decimal(discount),
                      valid_from=self._started, items=lambda rows: [
                          (row.get('item_code'), row.get('uom') or None) for row in rows or []
                      ] == [(item, None)]),
            children=(('Pricing Rule Item Code', ('item_code',)),))

    def set_credit_limit(self, customer, company, limit):
        """Upsert one company limit, retaining other companies and clearing the bypass.

        Zero is refused: native zero can mean unlimited rather than a credit hold.
        A credit-management session role is required in addition to native permissions.
        Human approval binding remains a host activation gate (ERP-023 / ERP-008).
        Existing Accounts Settings.credit_controller exemptions remain untouched.
        Native submission hooks alone enforce exposure and receivable calculations.
        """
        self._require_credit_role()
        limit = _number(limit)
        self._doc('Company', company)
        doc = self._doc('Customer', customer, 'write')
        self._fields(doc, ['credit_limits'])
        self._fields(doc, ['company', 'credit_limit', 'bypass_credit_limit_check'],
                     doctype='Customer Credit Limit')
        matches = [r for r in doc.get('credit_limits') or [] if r.get('company') == company]
        if len(matches) > 1:
            raise TradingError('TRD-CREDIT')
        values = dict(company=company, credit_limit=limit, bypass_credit_limit_check=0)
        if matches:
            matches[0].update(values)
        else:
            doc.append('credit_limits', values)
        return self._save(doc)

    def _rep(self, name, action='read'):
        doc = self._doc('Sales Person', name, action)
        self._fields(doc, ['commission_rate'], write=(action == 'write'))
        if doc.get('is_group') != 0 or doc.get('enabled') != 1:
            raise TradingError('TRD-REP')
        return doc

    def set_commission_rate(self, sales_person, rate):
        """Set a master percentage for future attribution; never post or settle a commission."""
        rate = _number(rate, percent=True, zero=True)
        doc = self._rep(sales_person, 'write')
        doc.set('commission_rate', rate)
        return self._save(doc)

    def set_sales_team(self, order, allocations):
        """Replace attribution on a draft order using current, permission-checked master rates.

        Inputs contain only rep names and shares. Native save computes the informational
        allocated amounts/incentives. No accrued liability, payment or payroll is created.
        """
        doc = self._doc('Sales Order', order, 'write')
        self._fields(doc, ['sales_team'])
        self._fields(doc, ['sales_person', 'allocated_percentage', 'commission_rate'],
                     doctype='Sales Team')
        if doc.get('docstatus') != 0:
            raise TradingError('TRD-DRAFT')
        self._doc('Company', doc.get('company'))
        if not isinstance(allocations, list) or not 1 <= len(allocations) <= 100:
            raise TradingError('TRD-TEAM')
        team, seen, total = [], set(), Decimal(0)
        for row in allocations:
            if not isinstance(row, dict) or set(row) != {'sales_person', 'allocated_percentage'}:
                raise TradingError('TRD-TEAM')
            name = _text(row['sales_person'])
            share = _number(row['allocated_percentage'], percent=True)
            if name in seen:
                raise TradingError('TRD-TEAM')
            seen.add(name)
            rep = self._rep(name)
            rate = _number(rep.get('commission_rate'), percent=True, zero=True)
            team.append(dict(sales_person=name, allocated_percentage=share, commission_rate=rate))
            total += Decimal(share)  # Share validation only; the engine calculates every amount.
        if total != 100:
            raise TradingError('TRD-TEAM')
        doc.set('sales_team', team)
        return self._save(doc)
