/** Format kobo/naira amounts for Paper Brutalism money surfaces (JetBrains Mono). */
export function formatNaira(amount: number): string {
  return withSign(amount, 2);
}

/**
 * Headline totals: "₦1,625,000" when there are no kobo, "₦1,625,000.50" when
 * there are. Tables keep formatNaira so their columns line up.
 */
export function formatNairaTotal(amount: number): string {
  return withSign(amount, Number.isInteger(Math.round(amount * 100) / 100) ? 0 : 2);
}

function withSign(amount: number, digits: number): string {
  const formatted = new Intl.NumberFormat("en-NG", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(Math.abs(amount));
  // Discount lines are negative: "−₦15,000.00", not "₦-15,000.00".
  return amount < 0 ? `−₦${formatted}` : `₦${formatted}`;
}
