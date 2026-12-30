import ast
import os
import random
from datetime import datetime
from typing import Any, Optional

import bcrypt
import pandas as pd
import pymongo


class LoginManager:
    """Handles user registration and authentication against MongoDB."""

    def __init__(
        self,
        mongo_uri: Optional[str] = None,
        db_name: Optional[str] = None,
    ) -> None:
        resolved_uri = mongo_uri or os.getenv("MONGO_URI", "mongodb://localhost:27017/")
        resolved_db = db_name or os.getenv("MONGO_DB", "game_rental")
        self.client = pymongo.MongoClient(resolved_uri)
        self.db = self.client[resolved_db]
        self.collection = self.db["users"]

    def register_user(self, username: str, password: str) -> None:
        if username == "" or password == "":
            raise ValueError("Username and password are required.")
        if len(username) < 3 or len(password) < 3:
            raise ValueError("Username and password must be at least 3 characters.")
        if self.collection.find_one({"username": username}) is not None:
            raise ValueError(f"User already exists: {username}.")

        password_bytes = password.encode("utf-8")
        hashed_password = bcrypt.hashpw(password_bytes, bcrypt.gensalt())
        self.collection.insert_one(
            {
                "username": username,
                "password": hashed_password,
                "rented_games": [],
            }
        )

    def login_user(self, username: str, password: str) -> Optional[dict[str, Any]]:
        user = self.collection.find_one({"username": username})
        if user is None:
            raise ValueError("Invalid username or password")

        password_bytes = password.encode("utf-8")
        if not bcrypt.checkpw(password_bytes, user["password"]):
            raise ValueError("Invalid username or password")

        print(f"Logged in successfully as: {username}")
        return user


class DBManager:
    """Manages schema validation, indexes, CSV ingestion, rentals, and analytics."""

    def __init__(
        self,
        mongo_uri: Optional[str] = None,
        db_name: Optional[str] = None,
    ) -> None:
        resolved_uri = mongo_uri or os.getenv("MONGO_URI", "mongodb://localhost:27017/")
        resolved_db = db_name or os.getenv("MONGO_DB", "game_rental")
        self.client = pymongo.MongoClient(resolved_uri)
        self.db = self.client[resolved_db]
        self.user_collection = self.db["users"]
        self.game_collection = self.db["games"]

        self._initialize_schema_and_indexes()

    def _initialize_schema_and_indexes(self) -> None:
        validator = {
            "$jsonSchema": {
                "bsonType": "object",
                "required": ["username", "password", "rented_games"],
                "properties": {
                    "username": {"bsonType": "string"},
                    "password": {"bsonType": "binData"},
                    "rented_games": {
                        "bsonType": "array",
                        "items": {
                            "bsonType": "object",
                            "required": ["game_id", "rental_date", "title"],
                            "properties": {
                                "game_id": {"bsonType": "objectId"},
                                "rental_date": {"bsonType": "date"},
                                "title": {"bsonType": "string"},
                            },
                        },
                    },
                },
            }
        }

        try:
            self.db.create_collection("users", validator=validator)
        except pymongo.errors.CollectionInvalid:
            self.db.command("collMod", "users", validator=validator)

        self.user_collection.create_index([("username", 1)], unique=True)
        self.game_collection.create_index([("platform", 1), ("scores.user", -1)])
        self.game_collection.create_index([("title", "text")])

    @staticmethod
    def _score_or_none(value: Any) -> Optional[float]:
        """Store a missing score as null, because NaN would turn averages into NaN."""
        return None if pd.isna(value) else float(value)

    def _get_rented_games(self, username: str) -> list[dict[str, Any]]:
        """Read the current rentals from the database, not from a login-time copy."""
        user = self.user_collection.find_one({"username": username})
        return (user or {}).get("rented_games") or []

    def load_csv(self, csv_path: str = "NintendoGames.csv") -> None:
        df = pd.read_csv(csv_path)
        df["genres"] = df["genres"].apply(
            lambda val: ast.literal_eval(val) if isinstance(val, str) else val
        )
        df["is_rented"] = False
        df["scores"] = df.apply(
            lambda row: {
                "user": self._score_or_none(row["user_score"]),
                "meta": self._score_or_none(row["meta_score"]),
            },
            axis=1,
        )
        df.drop(columns=["user_score", "meta_score"], inplace=True, errors="ignore")

        records = df.to_dict("records")
        for game in records:
            # The same title can be released on several platforms.
            key = {"title": game["title"], "platform": game["platform"]}
            if self.game_collection.find_one(key) is None:
                self.game_collection.insert_one(game)

    def rent_game(self, user: dict[str, Any], game_title: str) -> str:
        # Find and mark an available copy in one step, so it cannot be rented twice.
        game = self.game_collection.find_one_and_update(
            {"title": game_title, "is_rented": {"$ne": True}},
            {"$set": {"is_rented": True}},
        )
        if game is None:
            return "failure"

        rented_entry = {
            "game_id": game["_id"],
            "rental_date": datetime.now(),
            "title": game["title"],
        }
        self.user_collection.update_one(
            {"username": user["username"]},
            {"$push": {"rented_games": rented_entry}},
        )
        return "success"

    def return_game(self, user: dict[str, Any], game_title: str) -> str:
        for entry in self._get_rented_games(user["username"]):
            if entry.get("title") == game_title:
                game_id = entry["game_id"]
                self.user_collection.update_one(
                    {"username": user["username"]},
                    {"$pull": {"rented_games": {"game_id": game_id}}},
                )
                self.game_collection.update_one(
                    {"_id": game_id},
                    {"$set": {"is_rented": False}},
                )
                return "success"
        return "failure"

    def get_user_renting_details(self, username: str) -> list[dict[str, Any]]:
        pipeline = [
            {"$match": {"username": username}},
            {
                "$lookup": {
                    "from": "games",
                    "localField": "rented_games.game_id",
                    "foreignField": "_id",
                    "as": "gameDetails",
                }
            },
            {
                "$project": {
                    "_id": 0,
                    "gameDetails.title": 1,
                    "gameDetails.genres": 1,
                    "gameDetails.scores.user": 1,
                }
            },
        ]
        return list(self.user_collection.aggregate(pipeline))

    def recommend_games_by_genre(self, user: dict[str, Any]) -> list[str]:
        rented_games = self._get_rented_games(user["username"])
        if not rented_games:
            return ["No games rented"]

        genres: list[str] = []
        for entry in rented_games:
            game = self.game_collection.find_one({"_id": entry["game_id"]})
            if game and isinstance(game.get("genres"), list):
                genres.extend(game["genres"])

        if not genres:
            return ["No games rented"]

        chosen_genre = random.choice(genres)
        rented_ids = [entry["game_id"] for entry in rented_games]
        pipeline = [
            {
                "$match": {
                    "genres": chosen_genre,
                    "_id": {"$nin": rented_ids},
                }
            },
            {"$sample": {"size": 5}},
        ]
        recommended = self.game_collection.aggregate(pipeline)
        return [doc["title"] for doc in recommended if "title" in doc]

    def find_top_rated_games(self, min_score: float) -> list[dict[str, Any]]:
        cursor = self.game_collection.find(
            {"scores.user": {"$gte": min_score}},
            {"_id": 0, "title": 1, "scores.user": 1},
        ).sort("scores.user", -1)
        return list(cursor)

    def decrement_scores(self, platform_name: str) -> None:
        self.game_collection.update_many(
            {"platform": platform_name, "scores.user": {"$type": "number"}},
            {"$inc": {"scores.user": -1}},
        )

    def get_average_score_per_platform(self) -> dict[str, float]:
        pipeline = [
            {"$match": {"scores.user": {"$type": "number"}}},
            {"$group": {"_id": "$platform", "average_score": {"$avg": "$scores.user"}}},
            {
                "$project": {
                    "_id": 0,
                    "platform": "$_id",
                    "average_score": {"$round": ["$average_score", 3]},
                }
            },
        ]
        results = self.game_collection.aggregate(pipeline)
        return {
            doc["platform"]: doc["average_score"]
            for doc in results
            if doc.get("platform") is not None
        }

    def get_genres_distribution(self) -> dict[str, int]:
        pipeline = [
            {"$unwind": "$genres"},
            {"$group": {"_id": "$genres", "count": {"$sum": 1}}},
            {"$project": {"_id": 0, "genre": "$_id", "count": "$count"}},
        ]
        results = self.game_collection.aggregate(pipeline)
        return {
            doc["genre"]: doc["count"]
            for doc in results
            if doc.get("genre") is not None
        }

    def search_games_by_title(self, query: str) -> list[str]:
        cursor = self.game_collection.find(
            {"$text": {"$search": query}},
            {"_id": 0, "title": 1, "score": {"$meta": "textScore"}},
        ).sort([("score", {"$meta": "textScore"})])
        return [doc["title"] for doc in cursor if "title" in doc]
