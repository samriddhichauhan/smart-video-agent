from core.mcq_parser import parse_mcq_text


def test_parses_standard_format():
    text = """Question: What is AI?
A) Apples
B) Artificial Intelligence
C) Cars
D) Dogs
Correct Answer: B
"""
    [q] = parse_mcq_text(text)
    assert q.prompt == "What is AI?"
    assert q.options == ["Apples", "Artificial Intelligence", "Cars", "Dogs"]
    assert q.correct_option == 1


def test_tolerates_markdown_numbering_and_answer_text():
    text = """**Question 1:** First?
A. one
B. two
C. three
D. four
**Correct Answer:** D) four

2) Second
question wraps?
(A) w
(B) x
(C) y
(D) z
Answer: Option A
"""
    qs = parse_mcq_text(text)
    assert [q.prompt for q in qs] == ["First?", "Second question wraps?"]
    assert [q.correct_option for q in qs] == [3, 0]


def test_prompt_on_next_line():
    [q] = parse_mcq_text("Question:\nWhich?\nA) a\nB) b\nC) c\nD) d\nCorrect Answer: C")
    assert q.prompt == "Which?" and q.correct_option == 2


def test_incomplete_questions_skipped():
    text = "Question: missing options\nA) a\nCorrect Answer: A\n\nQuestion: no answer\nA) a\nB) b\nC) c\nD) d\n"
    assert parse_mcq_text(text) == []


def test_empty_input():
    assert parse_mcq_text("") == [] and parse_mcq_text(None) == []


def test_explanations():
    text = """Question 1: First?
A) a
B) b
C) c
D) d
**Correct Answer:** B
**Explanation:** Because of this.
A) is wrong, though.
---
Question 2: Second?
A) a
B) b
C) c
D) d
Correct Answer: C

Question 3: No options, so skipped
Correct Answer: A
Explanation: must not attach to question 2
"""
    first, second = parse_mcq_text(text)
    assert first.explanation == "Because of this. A) is wrong, though."
    assert second.explanation is None
