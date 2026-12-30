# MongoDB Game Rental System

A Python game rental and recommendation backend built with **MongoDB** and `pymongo`. It enforces document validation on user profiles, creates unique, compound, and text indexes, hashes passwords with `bcrypt`, and uses MongoDB aggregation pipelines and text search for rentals, recommendations, and analytics.

## Data Model

```mermaid
erDiagram
    USERS ||--o{ RENTED_GAMES : embeds
    RENTED_GAMES }o--|| GAMES : "game_id"
    USERS {
        ObjectId _id
        string username "unique index"
        binary password "bcrypt hash"
    }
    RENTED_GAMES {
        ObjectId game_id
        date rental_date
        string title
    }
    GAMES {
        ObjectId _id
        string title "text index"
        string platform "compound index with scores.user"
        array genres
        object scores "user, meta"
        bool is_rented
    }
```

Rentals are embedded in the user document, so one read returns a user together with the rented games. Each entry points to the full game document by `game_id`.

## Architecture & Key Features

- **Schema Validation & Indexes (`DBManager._initialize_schema_and_indexes`)**
  - Enforces a JSON Schema on the `users` collection (`username` as string, `password` as binary data, and `rented_games` as an array of objects with `game_id`, `rental_date`, and `title`).
  - Creates a unique index on `users.username`, a compound index on `games` (`platform` ascending, `scores.user` descending), and a text index on `games.title`.
- **Authentication (`LoginManager`)**
  - Validates input length and uniqueness before storing `bcrypt`-hashed passwords and initializing `rented_games`.
  - Authenticates users and returns matching user documents.
- **Rentals, Recommendations & Analytics (`DBManager`)**
  - `load_csv` ingests game records, parses list-formatted genres, nests `user` and `meta` scores under `scores`, initializes `is_rented: False`, stores missing scores as null, and avoids duplicate inserts by title and platform.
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

## Example

`load_csv` expects a CSV file with the columns `title`, `platform`, `genres`, `user_score` and `meta_score`. The output below comes from a file of 820 Nintendo games.

```python
from src.game_rental_system import DBManager, LoginManager

db = DBManager()
db.load_csv("NintendoGames.csv")

login = LoginManager()
login.register_user("dana", "secret")
user = login.login_user("dana", "secret")

db.rent_game(user, "Pikmin 4")          # 'success'
db.rent_game(user, "Pikmin 4")          # 'failure': already rented
db.get_user_renting_details("dana")
# [{'gameDetails': [{'title': 'Pikmin 4', 'genres': ['Strategy', 'Real-Time', 'General'], 'scores': {'user': 9.0}}]}]

db.find_top_rated_games(9.3)
# [{'title': 'Metal Torrent', 'scores': {'user': 9.6}}, {'title': 'Super Metroid', 'scores': {'user': 9.3}}]
db.get_average_score_per_platform()     # {'GBA': 8.205, 'GC': 8.182, 'N64': 8.111, ...}
db.return_game(user, "Pikmin 4")        # 'success'
```
