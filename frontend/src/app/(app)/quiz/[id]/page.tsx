import type { Metadata } from "next";
import { QuizPage } from "@/components/quiz/quiz-page";

export const metadata: Metadata = { title: "Quiz" };

export default async function Page({ params }: PageProps<"/quiz/[id]">) {
  return <QuizPage id={(await params).id} />;
}
