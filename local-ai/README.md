# Use an AI that never goes online

Most AI helpers run on someone else's computer. This one runs on yours. Your statements, your questions and the answers all stay home.

## What you need

- A fairly new computer. We used a Mac laptop (M1 Pro) with 32 GB of memory. The AI file is 6.6 GB, so we think 16 GB of memory is enough, but we have not tried it.
- [Ollama](https://ollama.com/download), which runs the AI.
- [pi](https://pi.dev), which lets the AI use the gator.
- `bsgator` as a command you can type from any folder ([how to get it](../README.md)).
- A copy of this project, for the script below.

All of these are free.

## Set it up

You need the internet for this part:

```sh
ollama pull qwen3.5:9b
```

Now unplug it, if you like. Add your statements, then start asking:

```sh
bsgator import my-statements --bank "My Bank" --currency USD
python3 local-ai/chat.py
```

On a Mac, the script also locks the AI in a box. It can reach the AI program on your computer and nothing else. On Windows and Linux there is no box yet, so unplug the internet if you want to be sure.

## How good is it?

We made a year of pretend statements, wrote 24 questions we knew the answers to, and marked the AI like a school test. The internet was blocked the whole time.

| `qwen3.5:9b` | Right | Time per question |
| --- | ---: | ---: |
| Thinks first (this is how `chat.py` runs it) | 24 of 24, twice in a row | about 1 minute |
| Answers right away (`chat.py --fast`) | 21, then 22 of 24 | about 24 seconds |

It also added a pile of statements from a bank the gator had never seen, by itself, three times out of three.

**It can still be wrong, and it will sound sure.** We used some of these questions to make the gator better, so expect a lower score on yours. If a number matters, check it with `bsgator report`, `bsgator balance` or `bsgator find NAME`. Those use plain math, not AI.

## Test another AI

```sh
uv run local-ai/quiz.py NAME --thinking   # the 24 questions
uv run local-ai/quiz.py NAME --file-it    # can it add statements by itself?
```

`NAME` is any [Ollama model](https://ollama.com/library) that can use tools. Tell us how yours did.
