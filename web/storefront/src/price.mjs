// Which published prices can be used (WEB-046): one rule for the service, which sells, and for the pages, which print.
// All listed currencies have two decimals. The contract leaves the unit open, so the list of units is this service's own.
export const CURRENCIES = ['EGP', 'SAR', 'AED', 'QAR'];
export const UNITS = ['pcs', 'kg', 'g', 'l', 'm', 'box'];

/** Whole minor units, zero or more, of a listed currency, for a listed unit. */
export const priced = ({ unitPrice, unit }) => Number.isSafeInteger(unitPrice?.minor) && unitPrice.minor >= 0
  && CURRENCIES.includes(unitPrice.currency) && UNITS.includes(unit);
