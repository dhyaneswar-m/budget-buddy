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

const SHORT_MONTHS = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
] as const;

const ISO_DATE_TOKEN_RE = /\b(\d{4})-(\d{2})-(\d{2})\b/g;

function getCurrentYearIst(): number {
  const formatted = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Kolkata",
    year: "numeric",
  }).format(new Date());
  return Number.parseInt(formatted, 10);
}

/**
 * Format a date-only string (`YYYY-MM-DD`) as `"Dec 5"` in the current year
 * or `"Dec 5, 2025"` in another year.
 *
 * Parses the string directly instead of calling `new Date(isoDate)` so values
 * NEVER shift backward/forward by a day across timezones.
 */
export function formatShortDate(isoDate: string | null | undefined, currentYear?: number): string {
  if (!isoDate) return "";
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(isoDate.trim());
  if (!match) return isoDate;
  const year = Number.parseInt(match[1], 10);
  const monthIdx = Number.parseInt(match[2], 10) - 1;
  const day = Number.parseInt(match[3], 10);
  if (monthIdx < 0 || monthIdx > 11 || day < 1 || day > 31) return isoDate;
  const refYear = currentYear ?? getCurrentYearIst();
  const base = `${SHORT_MONTHS[monthIdx]} ${day}`;
  return year === refYear ? base : `${base}, ${year}`;
}

/**
 * Replace any embedded ISO `YYYY-MM-DD` date tokens inside display prose
 * (such as "Why?" caveats or evidence strings) with `formatShortDate`.
 */
export function formatDatesInText(text: string, currentYear?: number): string {
  return text.replace(ISO_DATE_TOKEN_RE, (full) => formatShortDate(full, currentYear));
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
