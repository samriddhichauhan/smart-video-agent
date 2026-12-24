import type { Metadata } from "next";
import { QuizList } from "@/components/quiz/quiz-list";

export const metadata: Metadata = { title: "Quizzes" };

export default function Page() {
  return <QuizList />;
}
