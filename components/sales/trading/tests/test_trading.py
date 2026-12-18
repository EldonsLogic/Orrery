"""Native document boundary tests; the engine double enforces document permissions."""
from copy import deepcopy
from datetime import date
import json
from pathlib import Path

import pytest

from trading import TradingPack, TradingError


class Doc:
    """Small stateful document double; no calculation or permission bypass support."""

    def __init__(self, engine, **values):
        self.engine = engine
        self.values = values

    @property
    def doctype(self):
        return self.values.get('doctype')

    def get(self, key):
        return self.values.get(key)

    @property
    def name(self):
        return self.get('name') or 'new-record'

    def check_permission(self, action):
        if (self.get('doctype'), self.name, action) in self.engine.denied:
            raise PermissionError(action)

    def has_permlevel_access_to(self, fieldname, df=None, permission_type='read'):
        return (self.get('doctype'), self.name, permission_type + ':' + fieldname) not in self.engine.denied

    def update(self, values):
        self.values.update(values)

    def set(self, key, value):
        self.values[key] = value

    def append(self, key, value):
        self.values.setdefault(key, []).append(value)

    def save(self):
        self.check_permission('write')
        self.engine.saved.append(deepcopy(self.values))
        return self

    def insert(self):
        self.check_permission('create')
        dt, list_name = self.get('doctype'), self.get('price_list_name')
        if dt == 'Price List' and ('Price List', list_name) in self.engine.rows:
            raise Engine.DuplicateEntryError(dt)  # native unique name, checked without permissions
        self.engine.saved.append(deepcopy(self.values))
        if self.engine.persist:  # opt-in: later lookups see the record, as after a native insert
            name = list_name if dt == 'Price List' else f'{dt}-{len(self.engine.saved)}'
            self.values['name'] = name
            self.engine.rows[dt, name] = deepcopy(self.values)
        return self


ORIGINAL_INSERT = Doc.insert


class Context:
    """Independent request-context double."""

    site = 'synthetic-a'
    user = 'synthetic-user'


class Engine:
    """A site-local store which returns detached documents like a database reload."""

    class DuplicateEntryError(Exception):
        """Native-style duplicate-name error, exported on the engine module."""

    class utils:  # noqa: N801 - native module name
        """Date helpers as the engine exposes them, with a fixed site today."""
        today = staticmethod(lambda: '2026-12-18')
        getdate = staticmethod(lambda value: value if isinstance(value, date) else date.fromisoformat(value))

    def __init__(self):
        self.local = Context()
        self.session = Context()
        self.saved, self.denied, self.rows = [], set(), {}
        self.hidden, self.lists, self.get_all_calls = set(), [], 0
        self.persist, self.during_list = False, None
        self.roles = ['Accounts Manager']
        for dt, name, values in [
            ('Currency', 'QAR', {}), ('UOM', 'Unit', {}), ('Item', 'demo-item', {}),
            ('Company', 'demo-company', {'default_currency': 'QAR'}),
            ('Price List', 'Wholesale', {'price_list_name': 'Wholesale', 'selling': 1, 'buying': 0,
                                         'enabled': 1, 'currency': 'QAR'}),
            ('Selling Settings', 'Selling Settings', {'editable_price_list_rate': 0}),
            ('Customer', 'demo-customer', {'credit_limits': [
                {'company': 'other-company', 'credit_limit': '40', 'bypass_credit_limit_check': 0}]}),
            ('Sales Person', 'demo-rep', {'enabled': 1, 'is_group': 0, 'commission_rate': '3'}),
            ('Sales Order', 'demo-order', {'docstatus': 0, 'company': 'demo-company'}),
        ]:
            self.rows[dt, name] = dict(doctype=dt, name=name, **values)

    def get_roles(self, user):
        """Return roles for the authenticated test actor only."""
        assert user == self.session.user
        return self.roles

    def get_meta(self, doctype):
        return self

    def get_field(self, name):
        return name

    def get_doc(self, doctype, name):
        return Doc(self, **deepcopy(self.rows[doctype, name]))

    def new_doc(self, doctype):
        return Doc(self, doctype=doctype)

    def get_list(self, doctype, *, filters, fields, limit_page_length):
        """Like native get_list: refuses an unreadable doctype, silently omits hidden rows."""
        self.lists.append((doctype, filters, fields, limit_page_length))
        if ('list', doctype) in self.denied:
            raise PermissionError('read')
        if self.during_list:
            self.during_list()
        names = [name for (dt, name), row in self.rows.items()
                 if dt == doctype and (dt, name) not in self.hidden and _matches(row, filters)]
        return [{'name': name} for name in names][:limit_page_length]

    def get_all(self, doctype, **kwargs):
        """Trap: the permission-free list API, which the pack must never call."""
        self.get_all_calls += 1
        return [{'name': name} for dt, name in self.rows if dt == doctype]


def _matches(row, filters):
    """Evaluate the list filters the pack uses: '=', 'is not set' and one child-table '='."""
    for f in filters:
        if len(f) == 4:
            if not any(child.get(f[1]) == f[3] for child in row.get('items') or []):
                return False
        elif f[1:] == ['is', 'not set']:
            if row.get(f[0]):
                return False
        elif row.get(f[0]) != f[2]:
            return False
    return True


def pack(engine):
    """Construct the public boundary with a request-bound engine."""
    return TradingPack(engine)


def test_price_list_is_selling_only_and_native():
    e = Engine()
    assert pack(e).create_price_list('Wholesale AR', 'QAR') == 'new-record'
    assert e.saved == [dict(doctype='Price List', price_list_name='Wholesale AR',
                           currency='QAR', selling=1, buying=0, enabled=1)]


def test_item_price_keeps_explicit_decimal_and_uom():
    e = Engine()
    pack(e).create_item_price('Wholesale', 'demo-item', 'Unit', '12.50')
    assert e.saved[0]['price_list_rate'] == '12.50'
    assert e.saved[0]['uom'] == 'Unit'


def test_volume_discount_is_scoped_and_contains_no_expression():
    e = Engine()
    pack(e).create_volume_discount('Bulk', 'demo-company', 'Wholesale', 'demo-item', '10', '5')
    row = e.saved[0]
    assert (row['company'], row['for_price_list'], row['items']) == (
        'demo-company', 'Wholesale', [{'item_code': 'demo-item'}])
    assert row['discount_percentage'] == '5' and 'condition' not in row


def test_credit_upsert_preserves_other_company_and_disallows_zero_unlimited():
    e = Engine()
    pack(e).set_credit_limit('demo-customer', 'demo-company', '250')
    assert e.saved[0]['credit_limits'] == [
        {'company': 'other-company', 'credit_limit': '40', 'bypass_credit_limit_check': 0},
        {'company': 'demo-company', 'credit_limit': '250', 'bypass_credit_limit_check': 0}]


def test_credit_update_clears_bypass_without_replacing_other_rows():
    e = Engine()
    e.rows['Customer', 'demo-customer']['credit_limits'].append(
        dict(company='demo-company', credit_limit='10', bypass_credit_limit_check=1))
    pack(e).set_credit_limit('demo-customer', 'demo-company', '250')
    assert len(e.saved[0]['credit_limits']) == 2
    assert e.saved[0]['credit_limits'][1]['bypass_credit_limit_check'] == 0


def test_commission_uses_master_rate_and_native_draft_sales_team():
    e = Engine()
    p = pack(e)
    p.set_commission_rate('demo-rep', '2.5')
    p.set_sales_team('demo-order', [{'sales_person': 'demo-rep', 'allocated_percentage': '100'}])
    assert e.saved[0]['commission_rate'] == '2.5'
    assert e.saved[1]['sales_team'] == [dict(sales_person='demo-rep', allocated_percentage='100', commission_rate='3')]
    assert not {'incentives', 'allocated_amount', 'total_commission'} & e.saved[1].keys()


@pytest.mark.parametrize('method,args', [
    (TradingPack.create_price_list, ('Wholesale AR', 'QAR')),
    (TradingPack.create_item_price, ('Wholesale', 'demo-item', 'Unit', '12')),
    (TradingPack.create_volume_discount, ('Bulk', 'demo-company', 'Wholesale', 'demo-item', '10', '5')),
    (TradingPack.set_credit_limit, ('demo-customer', 'demo-company', '250')),
    (TradingPack.set_commission_rate, ('demo-rep', '3')),
    (TradingPack.set_sales_team, ('demo-order', [{'sales_person': 'demo-rep', 'allocated_percentage': '100'}])),
    (TradingPack.enforce_price_lists, ()),
])
def test_every_operation_fails_when_session_changes(method, args):
    e = Engine()
    p = pack(e)
    e.local.site = 'synthetic-b'
    with pytest.raises(TradingError, match='TRD-CONTEXT'):
        method(p, *args)
    assert not e.saved


@pytest.mark.parametrize('value', ['0', '-1', 'NaN', 'Infinity', True, 1.5, '1e3', ' 12 ', '9' * 25])
def test_invalid_credit_never_writes(value):
    e = Engine()
    with pytest.raises(TradingError, match='TRD-NUMBER'):
        pack(e).set_credit_limit('demo-customer', 'demo-company', value)
    assert not e.saved


@pytest.mark.parametrize('doctype,name,action', [
    ('Customer', 'demo-customer', 'write'), ('Company', 'demo-company', 'read'),
])
def test_credit_respects_document_and_company_permissions(doctype, name, action):
    e = Engine()
    e.denied.add((doctype, name, action))
    with pytest.raises(PermissionError):
        pack(e).set_credit_limit('demo-customer', 'demo-company', '250')
    assert not e.saved


def test_cannot_write_submitted_sales_order():
    e = Engine()
    e.rows['Sales Order', 'demo-order']['docstatus'] = 1
    with pytest.raises(TradingError, match='TRD-DRAFT'):
        pack(e).set_sales_team('demo-order', [{'sales_person': 'demo-rep', 'allocated_percentage': '100'}])
    assert not e.saved


@pytest.mark.parametrize('team', [[], [{'sales_person': 'demo-rep', 'allocated_percentage': '99'}],
    [{'sales_person': 'demo-rep', 'allocated_percentage': '50'}] * 2,
    [{'sales_person': 'demo-rep', 'allocated_percentage': '100', 'incentives': '500'}]])
def test_invalid_team_and_caller_calculated_incentives_are_rejected(team):
    e = Engine()
    with pytest.raises(TradingError):
        pack(e).set_sales_team('demo-order', team)
    assert not e.saved


def test_price_lists_must_be_enforced_before_prices_are_created():
    e = Engine()
    e.rows['Selling Settings', 'Selling Settings']['editable_price_list_rate'] = 1
    with pytest.raises(TradingError, match='TRD-PRICE'):
        pack(e).create_item_price('Wholesale', 'demo-item', 'Unit', '12')
    assert not e.saved


@pytest.mark.parametrize('user', ['', 'Guest'])
def test_anonymous_context_is_refused(user):
    e = Engine()
    e.session.user = user
    with pytest.raises(TradingError, match='TRD-CONTEXT'):
        pack(e)


def test_same_site_different_actor_is_refused():
    e = Engine()
    p = pack(e)
    e.session.user = 'other-user'
    with pytest.raises(TradingError, match='TRD-CONTEXT'):
        p.set_commission_rate('demo-rep', '5')
    assert not e.saved


@pytest.mark.parametrize('dt,name,action', [
    ('Price List', 'new-record', 'create'), ('Currency', 'QAR', 'read'),
    ('Selling Settings', 'Selling Settings', 'write'),
])
def test_price_list_creation_cannot_bypass_permissions(dt, name, action):
    e = Engine()
    e.denied.add((dt, name, action))
    with pytest.raises(PermissionError):
        pack(e).create_price_list('Wholesale AR', 'QAR')
    assert not e.saved


def test_missing_link_propagates_and_never_writes():
    e = Engine()
    with pytest.raises(KeyError):
        pack(e).create_item_price('Wholesale', 'missing-item', 'Unit', '12')
    assert not e.saved


def test_company_currency_mismatch_is_refused():
    e = Engine()
    e.rows['Company', 'demo-company']['default_currency'] = 'USD'
    with pytest.raises(TradingError, match='TRD-CURRENCY'):
        pack(e).create_volume_discount('Bulk', 'demo-company', 'Wholesale', 'demo-item', '10', '5')
    assert not e.saved


@pytest.mark.parametrize('field,value,key', [
    ('enabled', 0, 'TRD-REP'), ('is_group', 1, 'TRD-REP'),
    ('commission_rate', '101', 'TRD-NUMBER'), ('commission_rate', '', 'TRD-NUMBER'),
    ('commission_rate', None, 'TRD-NUMBER'), ('commission_rate', 'abc', 'TRD-NUMBER'),
])
def test_ineligible_rep_and_invalid_master_rate_are_refused(field, value, key):
    e = Engine()
    e.rows['Sales Person', 'demo-rep'][field] = value
    with pytest.raises(TradingError, match=f'^{key}$'):
        pack(e).set_sales_team('demo-order', [{'sales_person': 'demo-rep', 'allocated_percentage': '100'}])
    assert not e.saved


def test_duplicate_company_credit_rows_fail_closed():
    e = Engine()
    e.rows['Customer', 'demo-customer']['credit_limits'] = [dict(company='demo-company')] * 2
    with pytest.raises(TradingError, match='TRD-CREDIT'):
        pack(e).set_credit_limit('demo-customer', 'demo-company', '10')
    assert not e.saved


@pytest.mark.parametrize('name', ['', ' padded ', 'x\n', 'x' * 141])
def test_invalid_record_names_are_refused(name):
    e = Engine()
    with pytest.raises(TradingError, match='TRD-TEXT'):
        pack(e).create_price_list(name, 'QAR')
    assert not e.saved


def test_enforcing_price_lists_preserves_other_settings():
    e = Engine()
    e.rows['Selling Settings', 'Selling Settings'].update(editable_price_list_rate=1, unrelated='keep')
    pack(e).enforce_price_lists()
    assert e.saved[0]['editable_price_list_rate'] == 0 and e.saved[0]['unrelated'] == 'keep'


def test_arabic_names_are_preserved_as_data():
    e = Engine()
    pack(e).create_price_list('أسعار الجملة', 'QAR')
    assert e.saved[0]['price_list_name'] == 'أسعار الجملة'


@pytest.mark.parametrize('action', ['read', 'write'])
def test_hidden_credit_table_is_refused_without_returning_amounts(action):
    e = Engine()
    e.denied.add(('Customer', 'demo-customer', action + ':credit_limits'))
    with pytest.raises(TradingError, match='^TRD-FIELD$'):
        pack(e).set_credit_limit('demo-customer', 'demo-company', '250')
    assert not e.saved


@pytest.mark.parametrize('field', ['credit_limit', 'bypass_credit_limit_check'])
@pytest.mark.parametrize('action', ['read', 'write'])
def test_hidden_credit_child_fields_are_refused(field, action):
    e = Engine()
    e.denied.add(('Customer', 'demo-customer', action + ':' + field))
    with pytest.raises(TradingError, match='^TRD-FIELD$'):
        pack(e).set_credit_limit('demo-customer', 'demo-company', '250')
    assert not e.saved


@pytest.mark.parametrize('field', ['sales_person', 'allocated_percentage', 'commission_rate'])
@pytest.mark.parametrize('action', ['read', 'write'])
def test_hidden_sales_team_child_fields_are_refused(field, action):
    e = Engine()
    e.denied.add(('Sales Order', 'demo-order', action + ':' + field))
    with pytest.raises(TradingError, match='^TRD-FIELD$'):
        pack(e).set_sales_team('demo-order', [{'sales_person': 'demo-rep', 'allocated_percentage': '100'}])
    assert not e.saved


@pytest.mark.parametrize('action', ['read', 'write'])
def test_hidden_pricing_rule_item_child_field_is_refused(action):
    e = Engine()
    e.denied.add(('Pricing Rule', 'new-record', action + ':item_code'))
    with pytest.raises(TradingError, match='^TRD-FIELD$'):
        pack(e).create_volume_discount('Bulk', 'demo-company', 'Wholesale', 'demo-item', '10', '5')
    assert not e.saved


@pytest.mark.parametrize('action', ['read', 'write'])
def test_hidden_default_price_list_setting_field_is_refused(action):
    e = Engine()
    e.denied.add(('Selling Settings', 'Selling Settings', action + ':selling_price_list'))
    with pytest.raises(TradingError, match='^TRD-FIELD$'):
        pack(e).create_price_list('Wholesale AR', 'QAR')
    assert not e.saved


@pytest.mark.parametrize('roles', [[], ['Sales User'], ['Accounts User'], None, 'Accounts Manager', [{}]])
def test_credit_rejects_unprivileged_or_invalid_session_roles_despite_customer_write(roles):
    e = Engine()
    e.roles = roles
    e.get_doc('Customer', 'demo-customer').check_permission('write')
    with pytest.raises(TradingError, match='^TRD-ROLE$'):
        pack(e).set_credit_limit('demo-customer', 'demo-company', '250')
    assert not e.saved


@pytest.mark.parametrize('role', ['Credit Controller', 'Accounts Manager', 'System Manager'])
def test_credit_allows_explicit_credit_management_roles(role):
    e = Engine()
    e.roles = [role]
    assert pack(e).set_credit_limit('demo-customer', 'demo-company', '250') == 'demo-customer'
    assert len(e.saved) == 1


def test_credit_role_lookup_failure_is_a_clean_domain_error():
    e = Engine()

    def unavailable(user):
        raise RuntimeError('internal role service details')

    e.get_roles = unavailable
    with pytest.raises(TradingError, match='^TRD-ROLE$'):
        pack(e).set_credit_limit('demo-customer', 'demo-company', '250')
    assert not e.saved


def test_credit_rechecks_roles_after_pack_construction():
    e = Engine()
    p = pack(e)
    e.roles = ['Sales User']
    with pytest.raises(TradingError, match='^TRD-ROLE$'):
        p.set_credit_limit('demo-customer', 'demo-company', '250')
    assert not e.saved


@pytest.mark.parametrize('rate', ['not-a-number', None, 3.5])
def test_non_numeric_master_commission_returns_number_key_and_safe_reason(rate):
    e = Engine()
    e.rows['Sales Person', 'demo-rep']['commission_rate'] = rate
    with pytest.raises(TradingError, match='^TRD-NUMBER$') as error:
        pack(e).set_sales_team('demo-order', [{'sales_person': 'demo-rep', 'allocated_percentage': '100'}])
    assert getattr(error.value, 'reason', None) == 'expected_decimal_string'
    assert not e.saved


@pytest.mark.parametrize('discount,accepted', [('99.99', True), ('100', False), ('100.000000001', False), ('0', False)])
def test_discount_cap_and_native_priority_and_validity_defaults(discount, accepted):
    e = Engine()
    if accepted:
        pack(e).create_volume_discount('Bulk', 'demo-company', 'Wholesale', 'demo-item', '10', discount)
        assert e.saved[0]['discount_percentage'] == discount
        assert not {'priority', 'valid_from', 'valid_upto'} & e.saved[0].keys()
    else:
        with pytest.raises(TradingError, match='^TRD-NUMBER$'):
            pack(e).create_volume_discount('Bulk', 'demo-company', 'Wholesale', 'demo-item', '10', discount)
        assert not e.saved


@pytest.mark.parametrize('roles', [[], ['Sales User'], ['Sales Manager'], ['Guest']])
def test_credit_limit_rejects_non_credit_roles(roles):
    e = Engine()
    e.roles = roles
    with pytest.raises(TradingError, match='^TRD-ROLE$'):
        pack(e).set_credit_limit('demo-customer', 'demo-company', '250')
    assert not e.saved


@pytest.mark.parametrize('role', ['Credit Controller', 'Accounts Manager', 'System Manager'])
def test_credit_limit_allows_credit_roles(role):
    e = Engine()
    e.roles = [role]
    assert pack(e).set_credit_limit('demo-customer', 'demo-company', '250') == 'demo-customer'
    assert len(e.saved) == 1


@pytest.mark.parametrize('discount', ['100', '100.00'])
def test_volume_discount_rejects_full_free_item_discount(discount):
    e = Engine()
    with pytest.raises(TradingError, match='^TRD-NUMBER$'):
        pack(e).create_volume_discount('Bulk', 'demo-company', 'Wholesale', 'demo-item', '10', discount)
    assert not e.saved


def test_volume_discount_allows_below_100_percent():
    e = Engine()
    pack(e).create_volume_discount('Bulk', 'demo-company', 'Wholesale', 'demo-item', '10', '99.99')
    assert e.saved[0]['discount_percentage'] == '99.99'


def test_strings_catalog_has_review_status_and_expected_keys():
    strings = json.loads((Path(__file__).parent.parent / 'strings.json').read_text(encoding='utf-8'))
    expected = {
        'TRD-CONTEXT', 'TRD-TEXT', 'TRD-NUMBER', 'TRD-PRICE', 'TRD-CURRENCY',
        'TRD-CREDIT', 'TRD-REP', 'TRD-DRAFT', 'TRD-TEAM', 'TRD-FIELD', 'TRD-ROLE', 'TRD-CONFLICT',
    }
    assert set(strings) == expected
    for key, entry in strings.items():
        assert entry['ar'] and entry['en'], key
        assert entry['review'] == 'unreviewed', key
    assert 'مستأجر' in strings['TRD-CONTEXT']['ar']


# ERP-028 S1: keyed, repeat-safe create calls. Conflict rule: refuse, pending the S2 ADR.
ITEM_PRICE = dict(price_list='Wholesale', item_code='demo-item', uom='Unit', currency='QAR',
                  price_list_rate=12.5, valid_from='2026-01-01', packing_unit=0)
RULE = dict(title='Bulk', company='demo-company', currency='QAR', for_price_list='Wholesale',
            apply_on='Item Code', items=[{'item_code': 'demo-item'}], selling=1, buying=0, disable=0,
            price_or_product_discount='Price', rate_or_discount='Discount Percentage',
            min_qty=10.0, discount_percentage=5.0, valid_from='2026-01-01')
VOLUME = ('Bulk', 'demo-company', 'Wholesale', 'demo-item', '10', '5')


def seed(e, doctype, name, values, **changes):
    """Store a native-looking record (floats, default dates) the pack did not create."""
    e.rows[doctype, name] = dict(values, doctype=doctype, name=name, **changes)


def test_price_list_repeat_returns_existing_without_write():
    e = Engine()
    assert pack(e).create_price_list('Wholesale', 'QAR') == 'Wholesale'
    assert not e.saved
    e.denied.add(('Selling Settings', 'Selling Settings', 'write'))
    with pytest.raises(PermissionError):  # the default-list permission check also runs on a repeat
        pack(e).create_price_list('Wholesale', 'QAR')


@pytest.mark.parametrize('field,value', [('currency', 'USD'), ('enabled', 0), ('selling', 0), ('buying', 1)])
def test_price_list_differing_currency_refused_no_write(field, value):
    e = Engine()
    e.rows['Price List', 'Wholesale'][field] = value
    with pytest.raises(TradingError, match='^TRD-CONFLICT$'):
        pack(e).create_price_list('Wholesale', 'QAR')
    assert not e.saved


def test_price_list_hidden_existing_native_duplicate_maps_to_conflict():
    e = Engine()
    e.hidden.add(('Price List', 'Wholesale'))
    with pytest.raises(TradingError, match='^TRD-CONFLICT$'):
        pack(e).create_price_list('Wholesale', 'QAR')
    assert not e.saved


def test_item_price_repeat_returns_existing_without_write():
    e = Engine()
    seed(e, 'Item Price', 'ip-1', ITEM_PRICE)  # native float 12.5 equals the input '12.50'
    assert pack(e).create_item_price('Wholesale', 'demo-item', 'Unit', '12.50') == 'ip-1'
    assert not e.saved
    assert e.lists[-1][1] == [['price_list', '=', 'Wholesale'], ['item_code', '=', 'demo-item'],
                              ['uom', '=', 'Unit'], ['customer', 'is', 'not set'],
                              ['supplier', 'is', 'not set'], ['batch_no', 'is', 'not set']]


@pytest.mark.parametrize('field,value', [
    ('price_list_rate', 13.0), ('price_list_rate', None), ('price_list_rate', 12.500001),
    ('currency', 'USD'), ('valid_upto', '2027-01-01'), ('packing_unit', 6),
    ('valid_from', '2026-12-19'), ('valid_from', 'not-a-date'),  # review M1: a future start narrows
])
def test_item_price_rate_conflict_refused_no_write(field, value):
    e = Engine()
    seed(e, 'Item Price', 'ip-1', ITEM_PRICE, **{field: value})
    with pytest.raises(TradingError, match='^TRD-CONFLICT$'):
        pack(e).create_item_price('Wholesale', 'demo-item', 'Unit', '12.50')
    assert not e.saved


def test_item_price_ambiguous_match_refused():
    e = Engine()
    seed(e, 'Item Price', 'ip-1', ITEM_PRICE)
    seed(e, 'Item Price', 'ip-2', ITEM_PRICE, valid_from='2026-02-01')
    with pytest.raises(TradingError, match='^TRD-CONFLICT$'):
        pack(e).create_item_price('Wholesale', 'demo-item', 'Unit', '12.50')
    assert not e.saved


def test_item_price_for_one_customer_is_outside_the_key():
    e = Engine()
    seed(e, 'Item Price', 'ip-1', ITEM_PRICE, customer='demo-customer')
    assert pack(e).create_item_price('Wholesale', 'demo-item', 'Unit', '12.50') == 'new-record'
    assert len(e.saved) == 1


@pytest.mark.parametrize('start', ['2026-01-01', '2026-12-18', date(2026, 12, 18), None])  # today counts
def test_volume_discount_repeat_returns_existing_without_write(start):
    e = Engine()
    seed(e, 'Pricing Rule', 'PRLE-0001', RULE, valid_from=start)
    assert pack(e).create_volume_discount(*VOLUME) == 'PRLE-0001'
    assert not e.saved
    assert e.lists[-1][1] == [['company', '=', 'demo-company'], ['for_price_list', '=', 'Wholesale'],
                              ['apply_on', '=', 'Item Code'], ['selling', '=', 1],
                              ['Pricing Rule Item Code', 'item_code', '=', 'demo-item']]


@pytest.mark.parametrize('field,value', [
    ('min_qty', 20.0), ('discount_percentage', 7.5), ('title', 'Other'), ('currency', 'USD'),
    ('buying', 1), ('rate_or_discount', 'Rate'), ('price_or_product_discount', 'Product'),
    ('condition', 'doc.qty > 1'), ('valid_upto', '2027-01-01'),
    ('disable', 1),  # review M2: a disabled rule refuses; it is never re-enabled or bypassed
    ('valid_from', '2099-01-01'), ('valid_from', date(2026, 12, 19)), ('valid_from', 'not-a-date'),
    ('items', [{'item_code': 'demo-item'}, {'item_code': 'other-item'}]),
    ('items', [{'item_code': 'demo-item', 'uom': 'Box'}]), ('applicable_for', 'Customer'),
    ('max_qty', 50.0), ('min_amt', 100.0), ('max_amt', 100.0), ('margin_rate_or_amount', 2.0),
] + [(field, 'x') for field in (  # review M1: every field the pack leaves empty
    'customer', 'customer_group', 'territory', 'sales_partner', 'campaign', 'supplier',
    'supplier_group', 'warehouse', 'apply_rule_on_other', 'other_item_code', 'other_item_group',
    'other_brand', 'apply_multiple_pricing_rules', 'mixed_conditions', 'is_cumulative',
    'coupon_code_based', 'validate_applied_rule', 'promotional_scheme', 'promotional_scheme_id',
    'has_priority')] + [('priority', '2')])  # review item 29
def test_volume_discount_overlapping_rule_refused(field, value):
    e = Engine()
    seed(e, 'Pricing Rule', 'PRLE-0001', RULE, **{field: value})
    with pytest.raises(TradingError, match='^TRD-CONFLICT$'):
        pack(e).create_volume_discount(*VOLUME)
    assert not e.saved


@pytest.mark.parametrize('field,value', [  # review L1: outside the key, so not the same rule
    ('company', 'other-company'), ('for_price_list', 'Retail'), ('apply_on', 'Item Group'), ('selling', 0)])
def test_volume_discount_rule_outside_the_key_is_not_matched(field, value):
    e = Engine()
    seed(e, 'Pricing Rule', 'PRLE-0001', RULE, **{field: value})
    assert pack(e).create_volume_discount(*VOLUME) == 'new-record'
    assert len(e.saved) == 1


@pytest.mark.parametrize('doctype,name,field,value', [  # review L3: the loaded record, not the list
    ('Item Price', 'ip-1', 'price_list', 'wholesale'), ('Item Price', 'ip-1', 'item_code', 'Demo-Item'),
    ('Item Price', 'ip-1', 'uom', 'unit'), ('Item Price', 'ip-1', 'customer', 'demo-customer'),
    ('Item Price', 'ip-1', 'supplier', 'x'), ('Item Price', 'ip-1', 'batch_no', 'x'),
    ('Pricing Rule', 'PRLE-0001', 'company', 'Demo-Company'),
    ('Pricing Rule', 'PRLE-0001', 'for_price_list', 'wholesale'),
    ('Pricing Rule', 'PRLE-0001', 'apply_on', 'Item Group'), ('Pricing Rule', 'PRLE-0001', 'selling', 0),
])
def test_key_fields_are_rechecked_on_the_loaded_record(doctype, name, field, value):
    e = Engine()
    seed(e, 'Item Price', 'ip-1', ITEM_PRICE)
    seed(e, 'Pricing Rule', 'PRLE-0001', RULE)
    listed = e.get_list
    e.get_list = lambda *a, **k: (listed(*a, **k), e.rows[doctype, name].update({field: value}))[0]
    method, args = ((TradingPack.create_item_price, ('Wholesale', 'demo-item', 'Unit', '12.50'))
                    if doctype == 'Item Price' else (TradingPack.create_volume_discount, VOLUME))
    with pytest.raises(TradingError, match='^TRD-CONFLICT$'):
        method(pack(e), *args)
    assert not e.saved


def test_only_the_duplicate_name_error_becomes_a_conflict(monkeypatch):
    """Review L2: any other native insert error propagates unchanged."""
    def invalid(doc):
        raise RuntimeError('native validation')

    monkeypatch.setattr(Doc, 'insert', invalid)
    e = Engine()
    with pytest.raises(RuntimeError, match='^native validation$'):
        pack(e).create_price_list('Wholesale AR', 'QAR')
    assert not e.saved


def test_found_record_is_decided_by_presence_not_truthiness(monkeypatch):
    """Review L4: a found record whose ID is falsy is returned, never inserted again."""
    monkeypatch.setattr(TradingPack, '_existing', lambda self, *args: '')
    e = Engine()
    assert pack(e).create_price_list('Wholesale AR', 'QAR') == ''
    assert not e.saved


def test_volume_discount_hidden_rule_is_not_seen():
    """Pins the known limit (ERP-028 Q9): an unreadable rule looks absent, so a second rule is made."""
    e = Engine()
    seed(e, 'Pricing Rule', 'PRLE-0001', RULE)
    e.hidden.add(('Pricing Rule', 'PRLE-0001'))
    assert pack(e).create_volume_discount(*VOLUME) == 'new-record'
    assert len(e.saved) == 1


def test_lookup_is_permission_aware_and_uses_no_get_all():
    e = Engine()
    e.denied.add(('Price List', 'Wholesale', 'read'))
    with pytest.raises(PermissionError):  # a listed match is still loaded under read permission
        pack(e).create_price_list('Wholesale', 'QAR')
    e.denied = {('list', 'Item Price')}
    with pytest.raises(PermissionError):  # an unreadable doctype refuses the lookup itself
        pack(e).create_item_price('Wholesale', 'demo-item', 'Unit', '12.50')
    assert not e.saved and e.get_all_calls == 0
    assert [(dt, fields, limit) for dt, _, fields, limit in e.lists] == [
        ('Price List', ['name'], 2), ('Item Price', ['name'], 2)]
    source = (Path(__file__).parent.parent / 'trading.py').read_text(encoding='utf-8')
    assert 'get_all' not in source and 'ignore_permissions' not in source


def test_repeat_lookup_refuses_unreadable_compared_field():
    e = Engine()
    e.denied.add(('Price List', 'Wholesale', 'read:currency'))
    with pytest.raises(TradingError, match='^TRD-FIELD$'):
        pack(e).create_price_list('Wholesale', 'QAR')
    assert not e.saved


@pytest.mark.parametrize('doctype,method,args', [
    ('Price List', TradingPack.create_price_list, ('Wholesale', 'QAR')),
    ('Item Price', TradingPack.create_item_price, ('Wholesale', 'demo-item', 'Unit', '12.50')),
    ('Pricing Rule', TradingPack.create_volume_discount, VOLUME),
])
def test_repeat_needs_create_permission_before_lookup(doctype, method, args):
    e = Engine()
    seed(e, 'Item Price', 'ip-1', ITEM_PRICE)
    seed(e, 'Pricing Rule', 'PRLE-0001', RULE)
    e.denied.add((doctype, 'new-record', 'create'))
    with pytest.raises(PermissionError):
        method(pack(e), *args)
    assert not e.saved and not e.lists


def test_repeat_needs_field_write_access_like_a_create():
    e = Engine()
    seed(e, 'Pricing Rule', 'PRLE-0001', RULE)
    e.denied.add(('Pricing Rule', 'new-record', 'write:discount_percentage'))
    with pytest.raises(TradingError, match='^TRD-FIELD$'):
        pack(e).create_volume_discount(*VOLUME)
    assert not e.saved and not e.lists


@pytest.mark.parametrize('name', ['Wholesale', 'Wholesale AR'])  # repeat path, create path
def test_session_change_between_lookup_and_write_refused(name):
    e = Engine()
    p = pack(e)

    def switch_user():
        e.session.user = 'other-user'

    e.during_list = switch_user
    with pytest.raises(TradingError, match='^TRD-CONTEXT$'):
        p.create_price_list(name, 'QAR')
    assert e.lists and not e.saved


@pytest.mark.parametrize('method,args', [
    (TradingPack.create_price_list, ('Wholesale AR', 'QAR')),
    (TradingPack.create_item_price, ('Wholesale', 'demo-item', 'Unit', '12.50')),
    (TradingPack.create_volume_discount, VOLUME),
])
def test_repeat_call_writes_exactly_one_native_insert(method, args):
    e = Engine()
    e.persist = True
    p = pack(e)
    first = method(p, *args)
    assert method(p, *args) == first
    assert len(e.saved) == 1


def test_conflict_error_key_is_in_strings_json_both_locales():
    strings = json.loads((Path(__file__).parent.parent / 'strings.json').read_text(encoding='utf-8'))
    entry = strings['TRD-CONFLICT']
    assert entry['ar'] and entry['en'] and entry['review'] == 'unreviewed'


@pytest.mark.parametrize('value', ['1234567890.123456', '0.1234567890', '123456789012.1234', '1.0000000001'])
def test_keyed_creates_refuse_too_many_digits_before_any_write(value):  # review item 28
    for call in (lambda p: p.create_item_price('Wholesale', 'demo-item', 'Unit', value),
                 lambda p: p.create_volume_discount('Bulk', 'demo-company', 'Wholesale', 'demo-item', value, '5'),
                 lambda p: p.create_volume_discount('Bulk', 'demo-company', 'Wholesale', 'demo-item', '10', value)):
        e = Engine()
        with pytest.raises(TradingError, match='^TRD-NUMBER$') as error:
            call(pack(e))
        assert error.value.reason == 'outside_allowed_range'
        assert not e.saved and not e.lists


def test_keyed_creates_accept_fifteen_significant_digits():
    e = Engine()
    assert pack(e).create_item_price('Wholesale', 'demo-item', 'Unit', '123456.123456789') == 'new-record'


@pytest.mark.parametrize('doctype,call', [
    ('Item Price', lambda p: p.create_item_price('Wholesale', 'demo-item', 'Unit', '12.50')),
    ('Pricing Rule', lambda p: p.create_volume_discount(*VOLUME)),
])
def test_duplicate_error_on_other_doctypes_propagates_unchanged(doctype, call):  # review item 30
    e = Engine()
    boom = Engine.DuplicateEntryError(doctype)
    def insert(self):
        raise boom
    Doc.insert = insert
    try:
        with pytest.raises(Engine.DuplicateEntryError) as error:
            call(pack(e))
    finally:
        Doc.insert = ORIGINAL_INSERT
    assert error.value is boom
