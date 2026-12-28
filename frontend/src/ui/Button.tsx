import type { ButtonHTMLAttributes } from "react";

type ButtonProps = Omit<ButtonHTMLAttributes<HTMLButtonElement>, "className"> & {
  kind?: "primary" | "secondary";
};

export function Button({ kind = "primary", ...props }: ButtonProps) {
  const className = kind === "secondary" ? "button button-secondary" : "button";
  return <button type="button" {...props} className={className} />;
}
