"use client";

import Link from "next/link";
import { useState } from "react";
import { InlineError } from "@/components/states";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApiError, hardNavigate, session } from "@/lib/api";
import { safeNext } from "@/lib/format";

export function AuthForm({ mode, next }: { mode: "login" | "register"; next?: string }) {
  const registering = mode === "register";
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const query = next ? `?next=${encodeURIComponent(safeNext(next))}` : "";

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const email = String(form.get("email")).trim();
    const password = String(form.get("password"));
    if (registering && (password.length < 10 || !/\p{L}/u.test(password) || !/\d/.test(password))) {
      setErrors({ password: "Use at least 10 characters, with a letter and a number." });
      return;
    }
    setBusy(true);
    setErrors({});
    try {
      let signedIn = true;
      if (registering) {
        const display_name = String(form.get("display_name")).trim() || null;
        ({ signedIn } = await session.register({ email, password, display_name }));
      } else {
        await session.login({ email, password });
      }
      hardNavigate(signedIn ? safeNext(next) : `/login${query}`);
    } catch (error) {
      const known = error instanceof ApiError ? error : null;
      const fields = Object.fromEntries(
        (known?.details ?? []).filter((d) => ["email", "password", "display_name"].includes(d.field)).map((d) => [d.field, d.message]),
      );
      if (known?.code === "email_taken") fields.email = known.message;
      setErrors(Object.keys(fields).length ? fields : { form: known?.message ?? "Something went wrong. Try again." });
      setBusy(false);
    }
  }

  const field = (name: string, label: string, props: React.ComponentProps<"input">, hint?: string) => (
    <div className="space-y-2">
      <Label htmlFor={name}>{label}</Label>
      <Input
        id={name}
        name={name}
        aria-invalid={!!errors[name]}
        aria-describedby={errors[name] ? `${name}-error` : hint ? `${name}-hint` : undefined}
        {...props}
      />
      {errors[name] ? (
        <InlineError id={`${name}-error`}>{errors[name]}</InlineError>
      ) : (
        hint && <p id={`${name}-hint`} className="text-sm text-muted-foreground">{hint}</p>
      )}
    </div>
  );

  return (
    <>
      <h1 className="text-3xl font-semibold">{registering ? "Create your account" : "Log in"}</h1>
      <p className="mt-2 text-muted-foreground">
        {registering ? "Your videos, notes and quizzes stay private to you." : "Pick up where you left off."}
      </p>
      <form method="post" onSubmit={submit} className="mt-8 space-y-5">
        {errors.form && <InlineError>{errors.form}</InlineError>}
        {registering && field("display_name", "Name (optional)", { autoComplete: "name", maxLength: 100 })}
        {field("email", "Email", { type: "email", autoComplete: "email", required: true })}
        {field(
          "password", "Password",
          { type: "password", autoComplete: registering ? "new-password" : "current-password", required: true, maxLength: 128 },
          registering ? "At least 10 characters, with a letter and a number." : undefined,
        )}
        <Button type="submit" size="lg" className="w-full" disabled={busy}>
          {registering ? (busy ? "Creating account…" : "Create account") : busy ? "Logging in…" : "Log in"}
        </Button>
      </form>
      <p className="mt-6 text-sm text-muted-foreground">
        {registering ? "Already have an account? " : "New here? "}
        <Link className="font-medium text-foreground underline underline-offset-4" href={`${registering ? "/login" : "/register"}${query}`}>
          {registering ? "Log in" : "Create an account"}
        </Link>
      </p>
    </>
  );
}
