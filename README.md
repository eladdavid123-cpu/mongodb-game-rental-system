# MongoDB Game Rental System

A Python game rental and recommendation backend built with **MongoDB** and `pymongo`. It enforces document validation on user profiles, creates unique, compound, and text indexes, hashes passwords with `bcrypt`, and uses MongoDB aggregation pipelines and text search for rentals, recommendations, and analytics.

## Architecture & Key Features

- **Schema Validation & Indexes (`DBManager._initialize_schema_and_indexes`)**
  - Enforces a JSON Schema on the `users` collection (`username` as string, `password` as binary data, and `rented_games` as an array of objects with `game_id`, `rental_date`, and `title`).
  - Creates a unique index on `users.username`, a compound index on `games` (`platform` ascending, `scores.user` descending), and a text index on `games.title`.
- **Authentication (`LoginManager`)**
  - Validates input length and uniqueness before storing `bcrypt`-hashed passwords and initializing `rented_games`.
  - Authenticates users and returns matching user documents.
- **Rentals, Recommendations & Analytics (`DBManager`)**
  - `load_csv` ingests game records, parses list-formatted genres, nests `user` and `meta` scores under `scores`, initializes `is_rented: False`, and avoids duplicate inserts by title.
  - `rent_game` and `return_game` update rental availability and manage nested `rented_games` entries.
  - `get_user_renting_details`, `recommend_games_by_genre`, `find_top_rated_games`, `decrement_scores`, `get_average_score_per_platform`, `get_genres_distribution`, and `search_games_by_title` handle lookups, aggregations, updates, and relevance-ranked text search.

## Setup & Usage

### Prerequisites
- Python 3.10+
- Running MongoDB instance (`mongodb://localhost:27017/` by default)

### Installation

```bash
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
pip install -r requirements.txt
```
