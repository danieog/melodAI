# MelodAI

A hybrid music recommender that combines content-based filtering with retrieval-augmented generation (RAG). It searches 1,100+ songs, explains every result and rates how confident it is in each one.

I built it for CodePath's Applied AI Systems course, where the project ranked in the top 20% of student submissions.

## Features

- **Hybrid ranking:** structured preferences (genre, mood, energy, acousticness) blended with semantic search over song descriptions.
- **Free-text requests:** describe a vibe such as "upbeat summer road trip".
- **Explainable results:** each song lists the reasons behind its score.
- **Confidence scores:** every recommendation is rated Low, Medium or High.
- **RAG explanations:** genre and mood documents are retrieved and passed to `openai/gpt-oss-120b` (via Groq). Without a key, or if the call fails, a template explanation is used instead.
- **Record player web app:** drag or click the tonearm to play (with a record scratch) to hear a 30-second preview from Apple's iTunes where one is found, energy and acoustic dials, searchable mood and genre CD inserts, a list of 1 to 10 songs with a "why it works" breakdown for each, favorites, and a view of what was retrieved. Settings, results and favorites are saved in your browser.
- **Command-line tool** for the same pipeline.
- **Separate services:** ingestion, retrieval, ranking and the web app are built separately, and the last three scale on their own.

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
| [`ingestion.py`](src/melodai/ingestion.py), [`ingest.py`](src/melodai/ingest.py) | Loads, validates and publishes the catalog and documents |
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

## Technical stack

| Technology | Where it is used | How | Why |
|---|---|---|---|
| **Python 3.13** | Everything in `src/` and `scripts/` | Ingestion, ranking, retrieval, the web server and the command-line tool | One language for the data, ML and server code. The ingestion image needs only the standard library. |
| **sentence-transformers** (`all-MiniLM-L6-v2`) | [`retrieval.py`](src/melodai/retrieval.py) | Turns song descriptions, genre and mood documents, and free-text requests into vectors | A small model that runs on a CPU and needs no API key. It is quick enough to embed a request on each search. |
| **ChromaDB** | [`retrieval.py`](src/melodai/retrieval.py) | An in-memory vector index, rebuilt at start and searched by cosine similarity | A vector store with no server to run, which suits a catalog of about 1,150 songs. The cost is the rebuild at each start (see Limitations). |
| **PyTorch** (CPU build) | Retrieval image | Runs the embedding model | Required by sentence-transformers. The CPU build keeps the image smaller than the default one. |
| **NumPy** | Retrieval and ranking | Vector maths and score handling | Standard array library, already installed by the ML stack. |
| **pandas** | [`build_catalog.py`](scripts/build_catalog.py) only | Samples songs from the Spotify dataset and derives mood labels | Convenient for a one-off data job. It is left out of the service images. |
| **Groq API** (`openai/gpt-oss-120b`) via the `groq` client | [`generation.py`](src/melodai/generation.py) | Receives the preferences, the song and the retrieved genre and mood documents, and writes the explanation | Fast hosted inference. It is optional: a template explanation is used with no key or on failure. |
| **FastAPI + Uvicorn** | [`services/`](src/melodai/services) | The retrieval, ranking and web services, each its own HTTP app. The web service also serves the page | Typed request handling with little code. Separate apps let each stage scale on its own. |
| **httpx** | [`remote.py`](src/melodai/services/remote.py), [`previews.py`](src/melodai/services/previews.py), [`web.py`](src/melodai/services/web.py) | Calls between services, and the iTunes Search lookups for previews | One HTTP client for both service-to-service and external calls. |
| **Apple iTunes Search API** | [`previews.py`](src/melodai/services/previews.py), the web page | Finds a 30-second preview for each song by title and artist | A free source of previews that needs no account. |
| **python-dotenv** | `app.py`, `main.py`, ranking service | Loads `GROQ_API_KEY` and other settings from `.env` | Keeps the key out of the code and the repository. |
| **HTML, CSS and vanilla JavaScript** | [`web/`](src/melodai/web) | The record player page: dials, CD inserts, tonearm, results and favorites. Sound effects use the Web Audio API, and settings and favorites are kept in `localStorage` | No build step or framework to install. Browser storage means no accounts are needed. The Archivo font is loaded from Google Fonts. |
| **Docker + Docker Compose** | [`Dockerfile`](Dockerfile), [`docker-compose.yml`](docker-compose.yml) | One image per subsystem, with CPU limits and `--scale` for replicas | Lets each service scale independently and keeps each image to its own dependencies. |
| **nginx** | [`gateway.conf`](gateway.conf) | Gateway in front of the web replicas. It re-resolves Docker DNS every few seconds | A single published port that spreads requests across replicas. |
| **pytest + pytest-cov** | [`tests/`](tests) | Offline test suite with a 100% line-coverage gate | Catches regressions in ranking and in the service boundaries. |
| **GitHub Actions** | [`tests.yml`](.github/workflows/tests.yml) | Runs the tests on pushes and pull requests | Keeps the main branch passing. |
| **Mermaid** | This README | The architecture diagrams | Diagrams stay in text and render on GitHub. |

The data comes from the [Spotify Tracks Dataset](https://huggingface.co/datasets/maharshipandya/spotify-tracks-dataset) plus 187 hand-picked songs. See [Data](#data).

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
py src/app.py
```

Command line (`python src/main.py --help` lists all options):

```bash
py src/main.py --genre jazz --mood chill --energy 3 --acousticness 8 -k 3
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

By default everything runs in one process. In Docker, each subsystem is its own image:

```mermaid
flowchart LR
    I[Ingestion job] -->|catalog.json| R[Retrieval x N]
    I -->|catalog.json| K[Ranking x N]
    B[Browser] --> G[Gateway] --> W[Web x N] --> K --> R
```

| Subsystem | What it does | Main dependencies | Image size |
|---|---|---|---|
| Ingestion | Validates the data, publishes a catalog snapshot, then exits | Python only | 177 MB |
| Retrieval | Embeds requests and searches | PyTorch, sentence-transformers, ChromaDB | 2.67 GB |
| Ranking | Scoring, confidence and explanations | FastAPI, Groq client | 294 MB |
| Web | Serves the page and forwards requests to ranking | FastAPI | 292 MB |

All images share the `melodai` source package, with separate dependency lists in [`requirements/`](requirements). [A test](tests/test_boundaries.py) fails if importing one service pulls in libraries it should not need.

```bash
docker compose up --build --scale retrieval=3 --scale ranking=2 --scale web=2
```

Then open http://127.0.0.1:8501. If that port is taken, set `MELODAI_PORT`.

- **Updating the songs:** edit the files in `data/`, then run `docker compose run --rm ingestion` and `docker compose restart retrieval ranking web`.
- **If retrieval fails:** ranking continues on your settings alone and says so.
- **Network:** only the gateway is published, on this computer only. The services have no authentication.

Without Docker, the same services run as local processes, each in its own terminal:

```bash
py -m uvicorn melodai.services.retrieval_api:create_app --factory --app-dir src --port 8001
MELODAI_RETRIEVAL_URLS=http://127.0.0.1:8001 py -m uvicorn melodai.services.ranking_api:create_app --factory --app-dir src --port 8000
MELODAI_API_URL=http://127.0.0.1:8000 py src/app.py
```

In PowerShell, set variables first with `$env:NAME = "value"`.

### Scaling results

Requests per second with no failed requests, measured by [`load_test_docker.py`](scripts/load_test_docker.py):

| Service scaled | 1 replica | 2 replicas | 4 replicas | Load |
|---|---|---|---|---|
| Retrieval | 40 | 85 | 144 | Free-text requests |
| Ranking | 195 | 221 | 275 | No preferences, so no search |
| Web | 120 | 242 | 387 | No preferences, so no search |

- **Setup:** one 24-thread computer running both Docker and the load generator. Other services were held at 4 replicas. Retrieval was limited to 2 CPUs per replica, ranking and web to 1.
- **No AI explanations** were requested, so these figures say nothing about Groq.
- **Ranking gains less** from extra replicas. The cause has not been investigated.
- **Short runs vary.** A run with half as many retrieval requests gave 28, 36 and 117.
- **Ingestion is a one-off job,** so it was not load tested.

## Recommendation quality

`python scripts/evaluate.py` scores the top 5 results for the requests in [`eval_queries.json`](data/eval_queries.json):

| Requests | System | Precision@5 | nDCG@5 |
|---|---|---|---|
| 16 free text | **Hybrid** | **0.45** | **0.46** |
| | Popularity | 0.12 | 0.12 |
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
pytest --cov      # also fails if Python line coverage is below 100%
pytest -m live    # calls the real Groq API
```

The tests cover ranking order and weights, diversity limits, confidence bounds, retrieval, ingestion validation, the split services and their boundaries, the web server, quality floors and the fallback when the language model fails. They give particular attention to:

- **Sparse input:** empty profile, single preference, empty catalog, more results requested than exist, no knowledge documents.
- **Ambiguous input:** unknown genre or mood, conflicting preferences, gibberish free text.

Most tests use a small fake embedder; a few use the real model. [GitHub Actions](.github/workflows/tests.yml) runs the suite on pushes and pull requests. Line coverage is 100% for the Python in `src/` and `scripts/`; the tests of the scripts use stand-ins for Docker and server processes. The page's JavaScript has no automated tests and is not counted.

## Data

`data/songs.csv` holds 1,151 songs: 187 chosen by hand ([`seed_songs.csv`](data/seed_songs.csv)) and 964 sampled from the [Spotify Tracks Dataset](https://huggingface.co/datasets/maharshipandya/spotify-tracks-dataset) by Maharshi Pandya (BSD license), which was collected through Spotify's Web API.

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
- **Previews, not full songs.** They come from Apple's iTunes Search API, which receives the song's title and artist. Songs Apple's search could not match by title and artist (69 of the original 1,220, listed in [`no_preview.csv`](data/no_preview.csv)) were removed from the catalog, and `build_catalog.py` leaves them out. Apple may still fail to answer, and it limits how often it can be asked.
- **No accounts.** Settings and favorites stay in one browser, and clearing cookies and site data removes them.

## Project structure

```
src/melodai/            ingestion job, pipeline and evaluation
src/melodai/services/   retrieval, ranking and web services
src/melodai/web/        record player page
src/app.py              starts the web app
src/main.py             command-line tool
scripts/                catalog builder, evaluation, load tests
requirements/           dependencies for each service
data/                   songs, knowledge documents, evaluation requests
tests/                  pytest suite
model_card.md           intended use, behavior and risks
```

## Demo

[Loom walkthrough](https://www.loom.com/share/de9033fcf82644dda5d9be19604600c6) of an earlier version of the project. The interface and ranking have changed since.

## What's next

- Evaluate against real listener ratings and calibrate confidence.
- Favorite artists and user accounts.
