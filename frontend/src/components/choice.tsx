import { cn } from "@/lib/utils";

/** A row of options where one can be picked. */
export function Choice<T extends string>({ label, name, options, value, onChange, className }: {
  label: string; name: string; options: Record<T, string>; value: T | null; onChange: (value: T) => void; className?: string;
}) {
  return (
    <fieldset className={cn("flex flex-wrap items-center gap-x-3 gap-y-2 text-sm", className)}>
      <legend className="float-left mr-3 text-muted-foreground">{label}</legend>
      <div className="flex gap-1.5">
        {(Object.keys(options) as T[]).map((option) => (
          <label key={option} className="cursor-pointer rounded-lg border bg-card px-3 py-1.5 font-medium transition-colors hover:bg-accent has-checked:border-primary has-checked:bg-accent has-focus-visible:ring-3 has-focus-visible:ring-ring/50">
            <input type="radio" name={name} className="sr-only" checked={value === option} onChange={() => onChange(option)} />
            {options[option]}
          </label>
        ))}
      </div>
    </fieldset>
  );
}
