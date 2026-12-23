/**
 * Integer-paise INR formatting using Indian digit grouping (e.g. ₹1,23,456).
 * Mirrors backend/app/core/money.py so frontend never drifts by floating-point math.
 */

export function formatInr(paise: number, showDecimals?: boolean): string {
  const safe = Math.trunc(paise);
  const sign = safe < 0 ? "-" : "";
  const abs = Math.abs(safe);
  const rupees = Math.floor(abs / 100);
  const rem = abs % 100;

  const digits = String(rupees);
  let grouped = digits;
  if (digits.length > 3) {
    const tail = digits.slice(-3);
    let head = digits.slice(0, -3);
    const groups: string[] = [];
    while (head.length > 2) {
      groups.push(head.slice(-2));
      head = head.slice(0, -2);
    }
    if (head) groups.push(head);
    groups.reverse();
    grouped = `${groups.join(",")},${tail}`;
  }

  const includeDecimals = showDecimals ?? rem !== 0;
  if (includeDecimals) {
    return `${sign}₹${grouped}.${String(rem).padStart(2, "0")}`;
  }
  return `${sign}₹${grouped}`;
}

/**
 * Parse user rupee input (like "45,000" or "450.50") to exact integer paise.
 * Uses string splitting instead of `parseFloat(x) * 100` to avoid float bugs.
 */
export function parseRupeesToPaise(input: string): number | null {
  const cleaned = input.replace(/[₹,\s]/g, "").trim();
  if (!cleaned) return null;
  if (!/^\d+(\.\d{1,2})?$/.test(cleaned)) return null;
  const [rupeePart, paisePart = ""] = cleaned.split(".");
  const rupees = Number.parseInt(rupeePart, 10);
  const paise = Number.parseInt(paisePart.padEnd(2, "0"), 10);
  if (!Number.isSafeInteger(rupees)) return null;
  return rupees * 100 + paise;
}
