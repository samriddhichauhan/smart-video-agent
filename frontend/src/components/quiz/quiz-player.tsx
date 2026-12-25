"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, X } from "lucide-react";
import { useRef, useState } from "react";
import { InlineError } from "@/components/states";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { plural, shortDate } from "@/lib/format";
import { useAttempts } from "@/lib/queries";
import type { AttemptResult, Quiz } from "@/lib/types";
import { cn } from "@/lib/utils";

const LETTERS = "ABCDEFGHIJ";
const optionRow = "flex items-start gap-3 rounded-xl border bg-card px-4 py-3";

export function QuizPlayer({ quiz }: { quiz: Quiz }) {
  const client = useQueryClient();
  const { questions } = quiz;
  const [answers, setAnswers] = useState<(number | null)[]>(() => questions.map(() => null));
  const [index, setIndex] = useState(0);
  const [result, setResult] = useState<AttemptResult | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);

  // Move focus with the content, so keyboard and screen reader users aren't left behind.
  const focusHeading = () => requestAnimationFrame(() => heading.current?.focus());
  const go = (to: number) => { setIndex(to); focusHeading(); };

  const submit = useMutation({
    mutationFn: () => api.post<AttemptResult>(`/library/quizzes/${quiz.id}/attempts`, { answers }),
    onSuccess: (data) => {
      setResult(data);
      client.invalidateQueries({ queryKey: ["attempts", quiz.id] });
      client.invalidateQueries({ queryKey: ["progress"] });
      focusHeading();
    },
  });

  if (!questions.length) {
    return (
      <div>
        <p className="mb-4 text-sm text-muted-foreground">This quiz came back in a format that can’t be answered here, so here it is as text. It includes the answers.</p>
        <pre className="font-sans whitespace-pre-wrap">{quiz.raw_text}</pre>
      </div>
    );
  }

  if (result) {
    return (
      <div>
        <h2 ref={heading} tabIndex={-1} className="text-2xl font-semibold outline-none">You got {result.score} of {result.total}</h2>
        <p className="mt-1 text-muted-foreground">{Math.round((100 * result.score) / result.total)}%{quiz.difficulty && ` on the ${quiz.difficulty} level`}</p>
        <Button className="mt-4" onClick={() => { setAnswers(questions.map(() => null)); setResult(null); go(0); }}>Try again</Button>
        <ol className="mt-8 space-y-8">
          {questions.map((q, i) => {
            const r = result.results[i];
            return (
              <li key={q.id}>
                <h3 className="font-medium">{i + 1}. {q.prompt}</h3>
                <ul className="mt-3 space-y-2 text-sm">
                  {q.options.map((option, j) => {
                    const correct = j === r.correct_option;
                    const chosen = j === r.chosen_option;
                    if (!correct && !chosen) return null;
                    return (
                      <li key={j} className={cn(optionRow, correct ? "border-success" : "border-destructive")}>
                        {correct ? <Check className="mt-0.5 size-4 shrink-0 text-success" aria-hidden="true" /> : <X className="mt-0.5 size-4 shrink-0 text-destructive" aria-hidden="true" />}
                        <span className="flex-1">{option}</span>
                        <span className="shrink-0 text-muted-foreground">{correct ? (chosen ? "Your answer, correct" : "Correct answer") : "Your answer"}</span>
                      </li>
                    );
                  })}
                </ul>
                {r.chosen_option === null && <p className="mt-2 text-sm text-muted-foreground">You skipped this one.</p>}
                {r.explanation && <p className="mt-3 text-sm leading-relaxed"><span className="font-medium">Why: </span>{r.explanation}</p>}
              </li>
            );
          })}
        </ol>
        <p className="mt-8 text-sm text-muted-foreground">AI writes the questions, answers and explanations, and it can be wrong. If one looks off, check the video.</p>
        <Attempts quizId={quiz.id} />
      </div>
    );
  }

  const question = questions[index];
  const answered = answers.filter((a) => a !== null).length;
  const last = index === questions.length - 1;
  return (
    <div>
      <div className="flex items-center justify-between text-sm text-muted-foreground">
        <p>Question {index + 1} of {questions.length}</p>
        <p>{answered} answered</p>
      </div>
      <div className="mt-2 flex gap-1" aria-hidden="true">
        {questions.map((q, i) => (
          <span key={q.id} className={cn("h-1 flex-1 rounded-full", i === index ? "bg-foreground" : answers[i] !== null ? "bg-foreground/45" : "bg-border")} />
        ))}
      </div>

      <h2 ref={heading} tabIndex={-1} id={`q-${question.id}`} className="mt-6 text-lg font-semibold outline-none">{question.prompt}</h2>
      <div role="radiogroup" aria-labelledby={`q-${question.id}`} className="mt-4 space-y-2">
        {question.options.map((option, j) => (
          <label key={j} className={cn(optionRow, "cursor-pointer transition-colors hover:bg-accent has-checked:border-primary has-checked:bg-accent has-focus-visible:ring-3 has-focus-visible:ring-ring/50")}>
            <input
              type="radio" name={question.id} className="mt-1 size-4 shrink-0 accent-primary outline-none" checked={answers[index] === j}
              onChange={() => setAnswers((all) => all.map((a, i) => (i === index ? j : a)))}
            />
            <span><span className="mr-2 font-medium text-muted-foreground">{LETTERS[j]}</span>{option}</span>
          </label>
        ))}
      </div>

      <div className="mt-6 flex items-center justify-between gap-2">
        <Button variant="outline" disabled={index === 0} onClick={() => go(index - 1)}>Back</Button>
        {last ? (
          <Button disabled={submit.isPending || answered === 0} onClick={() => submit.mutate()}>{submit.isPending ? "Checking…" : "Check answers"}</Button>
        ) : (
          <Button onClick={() => go(index + 1)}>{answers[index] === null ? "Skip" : "Next"}</Button>
        )}
      </div>
      {last && answered > 0 && answered < questions.length && (
        <p className="mt-3 text-right text-sm text-muted-foreground">{plural(questions.length - answered, "question")} left blank</p>
      )}
      {submit.error && <div className="mt-4"><InlineError>{submit.error.message}</InlineError></div>}
      <Attempts quizId={quiz.id} />
    </div>
  );
}

function Attempts({ quizId }: { quizId: string }) {
  const { data } = useAttempts(quizId);
  if (!data?.length) return null;
  return (
    <section aria-label="Past attempts" className="mt-8">
      <h3 className="text-sm font-semibold">Past attempts</h3>
      <ul className="mt-2 divide-y text-sm">
        {data.slice(0, 5).map((a) => (
          <li key={a.id} className="flex justify-between py-2"><span>{a.score} of {a.total}</span><span className="text-muted-foreground">{shortDate(a.created_at)}</span></li>
        ))}
      </ul>
    </section>
  );
}
