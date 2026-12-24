import type { ButtonHTMLAttributes } from "react";

export function Button(props: Omit<ButtonHTMLAttributes<HTMLButtonElement>, "className">) {
  return <button type="button" {...props} className="button" />;
}
