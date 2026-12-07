# Model Card: MelodAI

## 1. Intended use

Song suggestions for demos and learning. It is not a production recommender.

## 2. How it works

A hybrid of content-based scoring and semantic retrieval, with an optional language model that writes explanations. Weights, the confidence formula and the pipeline diagram are in the [README](README.md#how-it-works).

| Component | Model or method |
|---|---|
| Content score | Weighted match on genre, mood, energy, acousticness |
| Embeddings | `all-MiniLM-L6-v2` |
| Vector store | ChromaDB, cosine similarity |
| Explanations | `openai/gpt-oss-120b` on Groq, with a template fallback |

The language model does not choose or reorder songs. It only describes the results.

## 3. Data

1,151 songs: 187 chosen by hand and 964 sampled from the [Spotify Tracks Dataset](https://huggingface.co/datasets/maharshipandya/spotify-tracks-dataset) (BSD license). Sampling takes the most popular tracks in each genre, with at most four per artist. Songs with no Apple preview were removed (`data/no_preview.csv`). Genre and mood documents are in `data/`.

## 4. Strengths

- Scores are deterministic and every result lists its reasons.
- Weak or empty input is reported as low confidence.
- Works without a language model key.

## 5. Limitations and bias

- **Popularity bias:** sampling favors popular tracks, and popularity breaks ties.
- **Coverage bias:** genres are uneven, and many musical traditions are absent.
- **Label quality:** sampled moods are derived by rule, and source genre tags are noisy.
- **Confidence is a heuristic,** not a calibrated probability.
- **Language model risk:** explanations may state things about a song that are not true. The prompt restricts it to the listed songs, but the output is not verified.
- **Privacy:** with a Groq key set, preferences and free text are sent to Groq.

## 6. Evaluation

| Requests | System | Precision@5 | nDCG@5 |
|---|---|---|---|
| 16 free text | Hybrid | 0.45 | 0.46 |
| | Popularity baseline | 0.12 | 0.12 |
| | Random baseline | 0.14 | 0.14 |
| 8 structured | Hybrid | 1.00 | 1.00 |

Relevance comes from attribute rules in `data/eval_queries.json`, not from listeners. The structured score is close to circular, since the rules use the attributes the ranker scores. The pytest suite also checks behavior, including sparse and ambiguous input.

## 7. Future work

- Repeat the evaluation with real listener ratings.
- Partial credit for related genres, and use of tempo, valence and danceability in scoring.
- A persistent vector index.
- Favorite artists and user accounts.

## 8. Reflection

Working through this project reinforced the value of modular design: keeping ranking, retrieval and the interface separate lets you change one without breaking the others. Retrieval-augmented generation makes explanations much more conversational, but adds engineering overhead in embeddings, index management and a language model.
