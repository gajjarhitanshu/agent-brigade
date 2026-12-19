# Evaluation

The contract and policy pack is evaluated on the **real local models** (qwen3:8b via Ollama, no hosted model), not on fakes.

```bash
make eval        # 8 questions over 3 synthetic contracts, about 25 minutes
```

**The corpus** is invented and generated locally (`backend/app/evals/contract_corpus.py`): a services agreement, an NDA and an employee handbook, with
deliberately missing clauses (no indemnity, no data protection, no non-compete). **The 8 questions**: five lookups (one needs the calculator, one needs
date arithmetic), one two-document comparison, and two unanswerable questions where the right answer is "not found in the documents".

**Grading** is deterministic: expected facts present, every statement carries a valid citation, every quotation is word for word (checked by the engine
and again independently against the stored text), unanswerable questions answered honestly, answer structure, and the review not flagged.

## Results

| Run | Completed | answers | cited | quotes verbatim | gaps stated | structure | review passed |
|---|---|---|---|---|---|---|---|
| 1 (first, before fixes) | 6/8 | 6/6 | 5/6 | 6/6 | 6/6 | 6/6 | 6/6 |
| 2 | 7/8 | 6/7 | 7/7 | 6/7 | 7/7 | 7/7 | 6/7 |
| 4 | 8/8 | 7/8 | 8/8 | 8/8 | 8/8 | 8/8 | 5/8 |
| **5 (last full run)** | **8/8** | **7/8** | **8/8** | **8/8** | **8/8** | **8/8** | **7/8** |
| 6 (the two unanswerable questions only, after the last fix) | 2/2 | 1/2 | 2/2 | 1/2 | 2/2 | 2/2 | 1/2 |

(A third full run stopped at question 6 because of a bug in the evaluation script itself, so it is not a result.)

## What it shows
- **7 of 8 questions correct** on the last full run. **No unverified quotation was ever served as if it were real.** A quote that cannot be verified is rejected, and if it stays wrong after the retries the answer is served *flagged* with the quote marked `UNVERIFIED`.
- **The "does the agreement contain an indemnity clause?" question is flaky.** The writer sometimes invents quotations for a clause that does not exist. The checks catch them every time, but the answer is then flagged, not clean.
- **A date that needs two clauses plus a calculation is still a miss.** Early runs gave a confidently wrong date computed from an "assumed" start date. Invented inputs are now refused, so the answer says the date is not specified. That is honest, but still wrong, because the term end is in a different clause. Code can refuse invented inputs; it cannot make an 8B model reason across clauses.
- Timing on a 16 GB Apple-silicon laptop: about 2 to 6 minutes and 15,000 to 60,000 tokens per question.

## What this means for use
Treat answers as a fast, cited first read, never as the final word. Open the cited clauses. A flagged answer is a signal to read the source yourself. The system can still misunderstand a clause that it quotes correctly. This is not legal advice.

## What went wrong along the way (so you can avoid it)
Fake-LLM tests passed while real runs failed, which is why this evaluation exists. Real runs showed that the local manager picked 2,000-token budgets for tasks needing 40,000 (budgets now come only from the pack), that Ollama sometimes aborts with "token repeat limit reached" (one retry with a different sampler), that models invent citations, dates and quotations (each now rejected by code), and that the local model's "thinking" mode made orders slow and broke JSON mode (`think: false`).
