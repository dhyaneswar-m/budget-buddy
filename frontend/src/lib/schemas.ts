import { z } from "zod";

export const loginSchema = z.object({
  email: z.string().trim().email("Enter a valid email address."),
  password: z.string().min(1, "Enter your password."),
});

export const registerSchema = z.object({
  display_name: z.string().trim().min(1, "Enter your name.").max(80, "Keep under 80 characters."),
  email: z.string().trim().email("Enter a valid email address."),
  password: z
    .string()
    .min(8, "Use at least 8 characters.")
    .max(128, "Keep password under 128 characters."),
});

export const profileSchema = z.object({
  display_name: z.string().trim().min(1, "Enter your name.").max(80),
  monthly_income_rupees: z.string().trim().optional(),
  income_day: z
    .number({ message: "Enter a day between 1 and 31." })
    .int("Enter a whole number.")
    .min(1, "Day must be 1–31.")
    .max(31, "Day must be 1–31."),
  budget_cycle_mode: z.enum(["calendar", "income_day"]),
  monthly_savings_rupees: z.string().trim().optional(),
  monthly_budget_rupees: z.string().trim().optional(),
});

export type LoginValues = z.infer<typeof loginSchema>;
export type RegisterValues = z.infer<typeof registerSchema>;
export type ProfileValues = z.infer<typeof profileSchema>;
