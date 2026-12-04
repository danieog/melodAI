# MelodAI

A hybrid music recommender that combines content-based filtering with retrieval-augmented generation (RAG). It searches 1,220 songs, explains every result and rates how confident it is in each one.

I built it for CodePath's Applied AI Systems course, where the project ranked in the top 20% of student submissions.

## Features

- **Hybrid ranking:** structured preferences (genre, mood, energy, acousticness) blended with semantic search over song descriptions.
- **Free-text requests:** describe a vibe such as "upbeat summer road trip".
- **Explainable results:** each song lists the reasons behind its score.
- **Confidence scores:** every recommendation is rated Low, Medium or High.
- **RAG explanations:** genre and mood documents are retrieved and passed to `openai/gpt-oss-120b` (via Groq). Without a key, or if the call fails, a template explanation is used instead.
- **Record player web app:** energy and acoustic dials, searchable mood and genre CD inserts, a list of 1 to 10 songs with a "why it works" breakdown for each, favorites, and a view of what was retrieved. Settings, results and favorites are saved in your browser.
- **Command-line tool** for the same pipeline.
- **Independently scalable services:** retrieval and ranking can run and be replicated separately.

## How it works

```mermaid
flowchart LR
    D[(songs.csv<br/>knowledge docs)] --> I[Ingestion]
    U[User preferences] --> C[Content scoring]
    U --> R[Semantic retrieval<br/>MiniLM + ChromaDB]
    I --> C
    I --> R
    C --> H[Hybrid ranking<br/>confidence + diversity]
    R --> H
    H --> G[Explanation<br/>Groq or template]
    R -- genre and mood docs --> G
    G --> O[Web app / CLI]
```

| Module | Responsibility |
|---|---|
| [`ingestion.py`](src/melodai/ingestion.py) | Loads and validates the catalog and documents |
| [`retrieval.py`](src/melodai/retrieval.py) | Embeds text and searches it |
| [`ranking.py`](src/melodai/ranking.py) | Content scoring, blending, confidence, diversity |
| [`generation.py`](src/melodai/generation.py) | Builds the prompt and explanation |
| [`pipeline.py`](src/melodai/pipeline.py) | Connects the stages |
| [`web/`](src/melodai/web) | The web page: HTML, CSS and JavaScript |
| [`services/`](src/melodai/services) | HTTP services for retrieval, ranking and the web page |
| [`evaluation.py`](src/melodai/evaluation.py) | Measures recommendation quality |
| [`app.py`](src/app.py), [`main.py`](src/main.py) | Start the web app and command-line tool |

The retriever and the language model client are passed into the pipeline, so either can be replaced, and tests run without them.

### Scoring

1. **Candidates:** the best content-based matches plus the closest semantic matches.
2. **Content score (0-1):** a weighted match on only the preferences you gave.

   | Strategy | Genre | Mood | Energy | Acousticness |
   |---|---|---|---|---|
   | `balanced` | 0.35 | 0.25 | 0.25 | 0.15 |
   | `genre_first` | 0.60 | 0.10 | 0.20 | 0.10 |
   | `mood_first` | 0.10 | 0.60 | 0.20 | 0.10 |

   A liked song gets +0.10 and a skipped song -0.10.
3. **Semantic score (0-1):** cosine similarity between your request and the song description, rescaled from the 0.15-0.60 range.
4. **Hybrid score:** `0.7 × content + 0.3 × semantic`. If only one signal exists, it is used alone.
5. **Diversity:** at most two songs per artist, and at most three per genre if you did not pick one.

### Confidence

```
confidence = score × (0.5 + 0.25 × completeness + 0.25 × agreement)
```

- **completeness:** how much you told the system (free text counts as two preferences).
- **agreement:** how closely the content and semantic scores agree.
- **Labels:** High is 0.70 or more, Medium is 0.45 or more, otherwise Low. With no preferences at all, songs are ordered by popularity with confidence 0.10.

This is a hand-tuned heuristic, not a probability that you will like a song. It has not been calibrated against listener feedback.

## Setup

Developed and tested on Python 3.13.

```bash
py -m venv .venv
.venv\Scripts\activate        # Windows
source .venv/bin/activate     # macOS / Linux
pip install -r requirements.txt
```

The first run downloads the `all-MiniLM-L6-v2` embedding model.

For AI-written explanations (optional), copy `.env.example` to `.env` and add a key from [console.groq.com](https://console.groq.com). When a key is set, your preferences, including free text and liked songs, are sent to Groq.

## Usage

Web app, then open http://127.0.0.1:8501:

```bash
python src/app.py
```

Command line (`python src/main.py --help` lists all options):

```bash
python src/main.py --genre jazz --mood chill --energy 3 --acousticness 8 -k 3
```

## Example output

Captured from the command line without a Groq key.

A detailed request:

```
$ python src/main.py --genre jazz --mood chill --energy 3 --acousticness 8 -k 3

 1. A Sunday Kind Of Love - Etta James [jazz]
    score 9.9/10 | confidence 0.99 (High)
    Genre matches (jazz); Mood matches (chill); Energy 2.8/10 (target 3.0); Acousticness 8.3/10 (target 8.0); Semantic similarity to your request: 0.60
 2. Perhaps, Perhaps, Perhaps - Doris Day [jazz]
    score 9.9/10 | confidence 0.99 (High)
    Genre matches (jazz); Mood matches (chill); Energy 2.7/10 (target 3.0); Acousticness 7.6/10 (target 8.0); Semantic similarity to your request: 0.75
 3. Sunrise - Norah Jones [jazz]
    score 9.9/10 | confidence 0.98 (High)
    Genre matches (jazz); Mood matches (chill); Energy 3.0/10 (target 3.0); Acousticness 9.4/10 (target 8.0); Semantic similarity to your request: 0.70
```

Free text only:

```
$ python src/main.py --vibe "upbeat summer road trip" -k 3

 1. Young Summer - Tungevaag [R&B]
    score 8.4/10 | confidence 0.63 (Medium)
    Semantic similarity to your request: 0.53
 2. The Boys Of Summer - Don Henley [country]
    score 8.0/10 | confidence 0.60 (Medium)
    Semantic similarity to your request: 0.51
 3. Summer High - AP Dhillon [hip-hop]
    score 7.1/10 | confidence 0.53 (Medium)
    Semantic similarity to your request: 0.47
```

A genre the catalog does not have:

```
$ python src/main.py --genre polka -k 3

 1. cellophane - FKA twigs [trip-hop]
    score 2.2/10 | confidence 0.14 (Low)
    Genre differs (trip-hop, you asked for polka); Semantic similarity to your request: 0.48
 ...
```

## Running as separate services

By default everything runs in one process. To scale parts separately, run them as services:

```mermaid
flowchart LR
    B[Browser] --> W[Web]
    W --> K[Ranking<br/>no ML model]
    K --> R1[Retrieval replica]
    K --> R2[Retrieval replica]
```

With Docker:

```bash
docker compose up --build --scale retrieval=3 --scale ranking=2
```

The Docker files have **not been built or run yet**. The same three services were checked as local processes:

```bash
uvicorn melodai.services.retrieval_api:create_app --factory --app-dir src --port 8001
MELODAI_RETRIEVAL_URLS=http://127.0.0.1:8001 uvicorn melodai.services.ranking_api:create_app --factory --app-dir src --port 8000
MELODAI_API_URL=http://127.0.0.1:8000 python src/app.py
```

Each line runs in its own terminal. In PowerShell, set variables first with `$env:NAME = "value"`. The retrieval and ranking services have no authentication, so keep them on a private network.

`MELODAI_RETRIEVAL_URLS` accepts a comma-separated list. Requests rotate between replicas, a failed one is skipped, and if none answers, ranking continues on your settings alone and says so.

### Retrieval scaling

`python scripts/load_test.py` starts real retrieval replicas, each limited to 2 CPU threads, on one 24-thread machine:

| Replicas | Requests/s | p95 latency |
|---|---|---|
| 1 | 51 | 761 ms |
| 2 | 97 | 635 ms |
| 4 | 194 | 399 ms |

This is the run at concurrency 32. Repeated runs were similar except one, where 2 replicas did no better than 1; the cause is unknown. With one of four replicas killed, none of 100 requests failed. Ranking-service throughput has not been load tested.

## Recommendation quality

`python scripts/evaluate.py` scores the top 5 results for the requests in [`eval_queries.json`](data/eval_queries.json):

| Requests | System | Precision@5 | nDCG@5 |
|---|---|---|---|
| 16 free text | **Hybrid** | **0.45** | **0.47** |
| | Popularity | 0.12 | 0.11 |
| | Random | 0.14 | 0.14 |
| 8 structured | **Hybrid** | **1.00** | **1.00** |
| | Content only | 1.00 | 1.00 |
| | Popularity | 0.03 | 0.03 |
| | Random | 0.01 | 0.01 |

A song counts as relevant if its attributes match a rule written for that request. These are proxy labels, not listener opinions. The structured result is close to circular, because the rules use the same attributes the ranker scores. Free text is the more informative test, and fewer than half of its results match.

To rate results by hand instead, use `--export ratings.csv`, fill in the last column, then `--score ratings.csv`.

## Testing

```bash
pytest            # offline apart from the one-time model download
pytest -m live    # calls the real Groq API
```

The tests cover ranking order and weights, diversity limits, confidence bounds, retrieval, ingestion validation, the split services, the web server, quality floors and the fallback when the language model fails. They give particular attention to:

- **Sparse input:** empty profile, single preference, empty catalog, more results requested than exist, no knowledge documents.
- **Ambiguous input:** unknown genre or mood, conflicting preferences, gibberish free text.

Most tests use a small fake embedder; a few use the real model. [GitHub Actions](.github/workflows/tests.yml) runs the suite on pushes and pull requests. The page's JavaScript has no automated tests.

## Data

`data/songs.csv` holds 1,220 songs: 200 chosen by hand ([`seed_songs.csv`](data/seed_songs.csv)) and 1,020 sampled from the [Spotify Tracks Dataset](https://huggingface.co/datasets/maharshipandya/spotify-tracks-dataset) by Maharshi Pandya (BSD license), which was collected through Spotify's Web API.

To rebuild it, download that dataset's `dataset.csv` and run:

```bash
python scripts/build_catalog.py path/to/dataset.csv
```

## Limitations

- **Mood labels are approximate.** For the sampled songs they are derived from valence, energy and danceability.
- **Genre labels are noisy.** They come from the source dataset, and some songs sit in surprising genres.
- **Uneven coverage.** There are no lofi songs, and `synthwave` and `folk rock` have one each.
- **Exact genre and mood matching.** "indie pop" does not partly match "pop".
- **Free text is shallow.** The embedding model often matches words in song titles, and a very vague request such as "music" can still score Medium.
- **No release years** for the sampled songs.
- **In-memory index**, rebuilt at each start. A much larger catalog would need a persistent one.
- **No accounts.** Settings and favorites stay in one browser, and clearing cookies and site data removes them.

## Project structure

```
src/melodai/            pipeline and evaluation
src/melodai/services/   retrieval, ranking and web services
src/melodai/web/        record player page
src/app.py              starts the web app
src/main.py             command-line tool
scripts/                catalog builder, evaluation, load test
data/                   songs, knowledge documents, evaluation requests
tests/                  pytest suite
model_card.md           intended use, behavior and risks
```

## Demo

[Loom walkthrough](https://www.loom.com/share/de9033fcf82644dda5d9be19604600c6) of an earlier version of the project. The interface and ranking have changed since.

## What's next

- Evaluate against real listener ratings and calibrate confidence.
- Favorite artists and user accounts.
