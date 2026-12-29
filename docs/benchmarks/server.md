# How much of a server Evidoc needs

Measured on 2026-12-30 with `docker-compose.production.yml` in test mode, so without waiting for a real AI model.

**Result:** about 1 GB of memory at rest and 2 GB under heavy load. It can take at most 4 GB.

**Environment:** Docker Desktop on Windows, 12 GB of memory. All containers were limited to 2 of 16 processor cores (x86), to be like the server that we want. That server has other cores (ARM), so its times will differ.

**Load:** 4 text documents of 149 KB (about 50 pages each) uploaded one after the other, and about a minute later 10 people who each ask the next question as soon as they have an answer, for 15 seconds. Two documents were still being processed at that time. Memory and processor were
read with `docker stats` about every 2 seconds, so short peaks can be missing.

| | Before | After |
|---|---|---|
| Memory at rest | 1.0 to 1.2 GB | 1.0 GB |
| Highest memory | 3.5 GB | **2.0 GB** |
| Of these, the API | 2.0 GB, its maximum | 0.7 GB |
| Highest processor use | everything it could get | 1.7 cores, on average 1.5 |

The load was a little different before: 6 documents of 375 KB and 16 cores. With 2 cores, the API reached 2.0 GB as well.

| With the final settings | |
|---|---|
| Question, 10 people without a pause | median 588 ms, 95% faster than 909 ms, 267 questions without an error |
| Document with 2, 12 and 50 pages, alone | 4 s, 5 s and 17 s |
| Another small project on the same server meanwhile | median 13 ms, slowest 43 ms |
| Disk | about 2.5 GB for the images, 0.1 GB for the data of the test |

## What was wrong

The API loads the search model at the first question. If 10 first questions came at the same moment, it loaded 10 models, and their memory was not given back:

| 1,500 questions by 10 people, one process | Model loaded | Memory |
|---|---|---|
| All at once from the beginning | 10 times | 945 MB |
| Model loaded before | once | 260 MB |

Now the others wait until the first one has loaded it. The test `test_the_model_is_loaded_once_even_if_many_ask_at_once` fails without this.

## Limits of this measurement

- Each number was measured once.
- Real people read before they ask again. 10 people without a pause are more than a demo needs.
- With a real AI model, an answer takes seconds, and most of that is waiting.
