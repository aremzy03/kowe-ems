import { forwardRef, type ButtonHTMLAttributes } from "react";
import { cn } from "@/lib/cn";

export type ButtonVariant =
  | "primary"
  | "secondary"
  | "inverted"
  | "destructive"
  | "ghost";

export type ButtonSize = "sm" | "md" | "lg";

export type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: ButtonVariant;
  size?: ButtonSize;
};

const variantClasses: Record<ButtonVariant, string> = {
  primary:
    "border-ink bg-accent-1 text-cream shadow-nb hover:shadow-nb-lg",
  secondary:
    "border-ink bg-paper-card text-ink shadow-nb hover:shadow-nb-lg",
  inverted:
    "border-ink bg-ink text-paper-card shadow-nb hover:shadow-nb-lg dark:shadow-[4px_4px_0_0_var(--color-accent-1)] dark:hover:shadow-[7px_7px_0_0_var(--color-accent-1)]",
  destructive:
    "border-ink bg-danger-ink text-paper-card shadow-nb hover:shadow-nb-lg",
  ghost:
    "border-transparent bg-transparent text-ink shadow-none hover:border-ink hover:bg-paper-card hover:shadow-nb-sm",
};

const sizeClasses: Record<ButtonSize, string> = {
  sm: "px-3 py-1.5 text-sm",
  md: "px-4 py-2 text-base",
  lg: "px-6 py-3 text-lg",
};

/**
 * Button styling for an element that isn't a <button>, such as a Next <Link>.
 * A link must not wrap a Button: that nests two controls and adds a tab stop.
 */
export function buttonClass({
  variant = "primary",
  size = "md",
  className,
}: { variant?: ButtonVariant; size?: ButtonSize; className?: string } = {}) {
  return cn(
    "nb-interactive inline-flex items-center justify-center gap-2 rounded-[var(--radius-nb)] border-2 font-heading font-semibold",
    variantClasses[variant],
    sizeClasses[size],
    className,
  );
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(
  (
    {
      className,
      variant = "primary",
      size = "md",
      type = "button",
      disabled,
      ...props
    },
    ref,
  ) => {
    return (
      <button
        ref={ref}
        type={type}
        disabled={disabled}
        className={buttonClass({
          variant,
          size,
          className: cn("disabled:pointer-events-none disabled:opacity-50", className),
        })}
        {...props}
      />
    );
  },
);

Button.displayName = "Button";
