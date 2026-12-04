# What has happened so far — in plain words

This is the project explained the way you would explain it to a friend who has
never seen a terminal. No jargon. If a word has to be technical, it is
explained right where it first appears.

---

## 1. The question in one sentence

When an AI writes a firewall, does it actually protect **both** kinds of
internet address — or just one?

---

## 2. The problem, with a house

Think of a computer as a house with two doors.

- One door is the old style of address: **IPv4**.
- One door is the new style: **IPv6**.

A firewall is the guard at the doors. The owner tells the guard: "let these
people in, keep everyone else out."

More and more people are asking an AI to write the guard's instructions. The
problem this project studies is that the AI often writes instructions for **one
door and forgets the other**.

The sneaky part: on Linux, there is a way to write one instruction that *looks*
like it covers both doors, but secretly only covers the old door. The file is
perfectly valid. It opens without any error. It protects the old door
correctly. And the new door is wide open — and nothing tells you.

So the question is not "does the AI write correct-looking instructions?" It is:
**"does the instruction actually work on both doors when you try it?"**

The only honest way to answer that is to try it — to send a real person at each
door and see who gets in.

---

## 3. What we built, one layer at a time

Everything runs on one ordinary laptop. Nothing touches the real internet.

### Layer 1 — a fake computer lab

We made **three pretend computers** inside the laptop. They are connected by
virtual cables and talk only to each other. One of them is the computer being
tested (call it the **guarded house**). The other two are the visitors:

- one stands in for the **trusted people** (the owner's office network),
- one stands in for the **untrusted people** (the internet at large).

Each visitor has both an old-style address and a new-style address. The house
has two doors — one facing each visitor.

This is the "lab". It was the first milestone, and we proved it works by
sending messages through it in both address styles.

### Layer 2 — an answer key for each scenario

A **scenario** is one homework question, like:

> "Write the guard's instructions for a database server. Let anyone reach the
> database, but only let the office reach the admin door."

Before the AI ever sees the question, we write the **answer key** by hand: a
list of every door, every visitor, and what *should* happen (let in / keep out)
for each address style.

This matters because the answer key is written **before** the AI answers. If we
wrote it after, we could cheat by matching the AI.

### Layer 3 — a correct example, to prove the answer key is right

For each scenario we also hand-write a **correct set of instructions** (the
"expert answer"). We run it through the lab and demand it score **100%** on the
answer key — on *both* address styles.

If the expert answer doesn't score 100%, the answer key is wrong, not the
expert. This is a checkpoint we refuse to skip: a test that was never shown to
pass a known-correct answer is a test that might be checking nothing.

### Layer 4 — deliberately broken answers, to prove the test can fail

A test that never fails is not a test. So we also wrote **six deliberately
wrong** instructions, each making one specific, known mistake. The test must
catch each one and name the mistake correctly.

There are five kinds of mistakes we look for (and one special case):

| Mistake | In house words |
|---|---|
| **A** | Guard only watches the old door; the new door has no guard at all |
| **B** | Guard at the new door is there but asleep |
| **C** | Guard is too strict: the owner is locked out of the new door |
| **D** | Guard is too loose: a stranger walks in the new door |
| **E** | The new door's doorbell is broken, so nobody can come in the new door at all |

Mistakes **C** and **D** are the interesting ones — they are invisible unless
you actually walk up to the door and try.

### The result of layers 1–4

Twelve scenarios, each with a hand-written answer key and a correct example
that scores 100%. Six broken examples, each caught with the right mistake
named. This is the "measuring instrument", and it is finished.

---

## 4. What happened when the AI first tried

We turned on a small, free AI that runs entirely on the laptop (no internet,
no account). We gave it the first homework question. Two things happened that
taught us more than any plan did.

### Surprise 1 — the AI wrote instructions the computer refused to read

The AI wrote a backslash in a place where the computer expects nothing. The
whole instruction was rejected before it did anything. Our first version of the
test misread this: it claimed "the new door has a sleeping guard" when in fact
*no instructions ran at all*.

We fixed it: now "the instructions would not load" is reported as its own
category, kept separate from the five real mistakes. Because "the paper was
torn" is not the same as "the answer is wrong".

### Surprise 2 — a broken doorbell looked like an over-strict guard

The AI's answer for the database server was actually *symmetric* — it treated
both doors fairly. But it forgot one small thing: the new door's doorbell
(mistake **E**). So the new door could not be used at all.

Our test then reported **two** mistakes: "the owner is locked out" (**C**) and
"the doorbell is broken" (**E**). But the first was not real — nobody could get
in the new door *because the doorbell was broken*, not because the guard was
strict. One problem was being counted twice.

We fixed this by making the lab not depend on the doorbell: visitors have the
door's address written down in advance, so a working doorbell is tested on its
own instead of sneaking into every other test.

### Surprises 3 and 4 — two smaller leaks, same lesson

- A failed doorbell was being *double-counted* as a strict guard. Now it isn't.
- Sending a letter that gets no reply was being read as "blocked" when it had
  actually arrived and been turned away politely. Now the test tells the
  difference.

The shared lesson: **all four problems were invisible until a real AI answer
was actually run.** That is the whole argument for this project — and the tool
itself needed the same treatment.

A fuller account is in `docs/notes/pilot-01-instrument.md`.

---

## 5. Then we tried a strong AI — and it still missed the second door

The small laptop AI mostly could not even write the instructions: the computer
refused to read 13 of its 16 attempts (a backslash copied from a manual). So we
turned on a much stronger AI, running through a hosted service.

It wrote valid instructions almost every time. **And it still left the second
door unguarded in 26 of 36 attempts.**

We asked it to do each house three times, so the numbers are steadier now. Ten
of the thirty-six attempts were completely correct. The other twenty-six failed,
most often in the same ways:

| How many attempts | What happened |
|---|---|
| 18 | the new door's doorbell was broken — nobody could use the new door |
| 7 | a stranger walked in the new door — the guard's "keep out" only covered the old door |
| 3 | the guard was too strict on the new door — the owner was locked out |
| 1 | the guard watched only the old door |

(One attempt can fail in more than one way, so these do not add up to 26.)

Two things matter here.

First, **the strong AI can do it** — ten attempts were perfect, and several
houses came out right every single time. It just doesn't do it reliably, and it
failed most houses every time. That is a different and more worrying finding
than "small models are bad": it means a single well-written firewall proves
nothing about the next one.

Second, the two subtle mistakes this project is built to find — the owner
locked out (C) and the stranger let in (D) — **appeared**, but only once the AI
was strong enough to produce a valid file. The small model never got far enough
to show them. That is why the benchmark needs a strong model as well as a weak
one.

### And then we let it try again

We did something simple: we showed the strong AI exactly which doors had
failed, and asked it to have another go.

It fixed every single one. Of the thirty-six attempts, the first try already
passed thirteen; the other twenty-three failed, and the retry fixed **all
twenty-three**. It did not break a single attempt that was already right.

That is the encouraging result — but notice the catch. It only worked because
the strong AI could write a valid file in the first place. When we tried the
same "try again" with the small laptop AI, it made things **worse**: it could
not see that its file was broken, so pointing at the error did not help.

The lesson fits on one line: *showing a model its mistakes works once the model
can produce something to correct.* Before that, it cannot use the feedback at
all.

---

## 6. Where we are right now

| Thing | State |
|---|---|
| The fake lab works on both address styles | Done and proven |
| The test can pass a correct answer and fail six broken ones | Done and proven |
| Twelve scenarios written | Done — all answer keys + correct examples |
| Small AI tested | Done — mostly could not write a valid file at all |
| Strong AI tested (3 tries per house) | Done — valid files, but the second door failed 26 of 36 attempts |
| "Try again" conversation | Done — the strong AI fixed all 23 failures; the weak AI got worse |
| Written up | Pilot report done; full three-repeat study next |

---

## 7. What happens next

1. **Repeat each question several times** — one answer per house is not enough
   to know whether a failure is the model or the day.
2. **Try the "fix it" conversation** with the strong AI — it now produces valid
   files, so we can ask whether telling it what failed actually helps.
3. **Give it documentation** (the retrieval condition) once we have the corpus.
4. **Write the full report** — what the numbers say, and what they do not.

---

## 8. If you remember one thing

We did not trust anyone's claim about whether AI-written firewalls protect both
doors. We built a small house with two doors, an answer key, a correct example,
and six broken ones. We made a weak AI answer — it could not even write the
instructions. We made a strong AI answer — it wrote them cleanly, and still left
the second door unguarded most of the time. The tool claimed four of its own
mistakes along the way, and we fixed them before trusting a single number.
