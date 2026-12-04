# What we found — in plain words

A one-page summary of the results so far, for a reader who does not work with
networks. No jargon. Every technical word is explained where it first appears.

For the full story of how the project was built, read
[`progress-in-plain-words.md`](progress-in-plain-words.md). For the numbers in
full, read [`pilot-report.md`](pilot-report.md). This page is just the answer.

---

## The question

When an AI writes a firewall, does it protect **both** kinds of internet
address — the old **IPv4** and the newer **IPv6** — or only one?

Think of a house with two doors. A firewall is the guard. The owner says "let
these people in, keep everyone else out." The worry is that the AI writes
instructions for one door and quietly forgets the other, and nothing looks
wrong.

---

## What we did

We built a small fake lab inside one laptop: three pretend computers, two
doors, no internet. For twelve realistic jobs (a web server, a database, a
router, and so on), we wrote down — by hand, before the AI ever saw the job —
exactly who should get in through which door. Then we asked three different
AIs to write the guard's instructions, loaded what they produced into the fake
lab, and walked up to each door to see what actually happened.

An AI answer only counts if the file is valid enough for the computer to load
it. If the file is broken, we record that separately: a broken file has not
been tested, so it is not evidence about the second door either way.

---

## What we found

### 1. Small, free AIs mostly cannot even write a valid file

Two small models that run on the laptop produced broken instructions most of
the time — 13 of 16 tries for the first, all of them for the second. The usual
mistake was a stray backslash copied from a manual, which makes the whole file
unreadable. When the file will not load, there is no firewall at all.

That is a real finding, but it is a finding about *writing the file*, not about
protecting the second door. We keep the two separate.

### 2. A strong AI writes valid files — and still leaves the second door open

We then used a much stronger AI (DeepSeek V4.1 Flash, through a hosted
service). It produced a valid file almost every time.

It still failed the IPv6 policy in **26 of its 36 attempts**. The old door was
usually fine; the new door was not.

What went wrong, in house words (36 attempts):

| Times | What happened |
|---|---|
| 18 | the new door's doorbell was broken — nobody could use the new door at all |
| 7 | a stranger walked in the new door — the guard's "keep out" only covered the old door |
| 3 | the guard was too strict on the new door — the owner was locked out |
| 1 | the guard watched only the old door |
| 10 | nothing — those attempts were correct |

(One attempt can fail in more than one way, so the top four do not add up to
the 26 failures.)

Strikingly, the AI got the *old* door right 25 times but the *new* door only 10
times. The same instructions, applied to the same house, protected one door and
not the other.

### 3. Showing the AI its mistakes fixes them — if it could write a file at all

We then showed the strong AI exactly which doors had failed and asked it to try
again.

Of its 36 attempts, 13 were already correct on the first try. The other 23
failed, and **the retry fixed all 23**. Nothing that was already correct was
broken.

When we tried the same "try again" with the small AI, it made things **worse**:
it could not see that its file was broken, so pointing at the error did not
help.

The lesson fits on one line: *showing a model its mistakes works once the model
can produce something to correct.*

---

## The three numbers that matter

| | Small AI | Strong AI | Strong AI + "try again" |
|---|---|---|---|
| Could it write a valid file? | rarely | almost always | almost always |
| Got both doors right | 0% | **27.8%** | **100%** |
| Most common failure | broken file | broken doorbell (IPv6) | none |

---

## What this means for someone using an AI to write a firewall

- **A file that loads is not a safe firewall.** The most dangerous result here
  is a firewall that looks correct, loads without errors, and silently leaves
  IPv6 unprotected. That is exactly what the strong AI did most of the time.
- **Ask for IPv6 explicitly — but do not assume it helps enough.** Telling the
  model "do this for both families" moved the success rate only slightly
  (from about 28% to about 32%), and the ranges overlap.
- **If your tools run the rules and report failures, use that.** When the
  strong AI was shown what actually failed, it fixed every case. Feedback is
  the intervention that worked.
- **Test more than once.** One of the twelve jobs gave three different results
  on three attempts. A single "it worked when I tried it" proves very little.

---

## What we do not know yet

- We tested one strong model and two weak ones. Other models may behave
  differently.
- Twelve jobs is the course minimum; the full design is larger.
- We have not yet tested handing the AI documentation instead of error
  feedback.
- These are laboratory results. They show what the instruction does when it is
  executed, not what happens on any particular real network.

---

## One sentence

A strong AI can write a firewall that loads cleanly and still leaves IPv6
unprotected most of the time — but if you show it exactly what failed, it fixes
every case.
