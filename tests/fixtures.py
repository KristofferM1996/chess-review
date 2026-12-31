"""Fictional Chess.com payloads and PGNs used across offline tests."""

from __future__ import annotations

from typing import Any

SAMPLE_WIN_PGN = """[Event "Live Chess"]
[Site "Chess.com"]
[Date "2026.01.15"]
[White "alice_chess"]
[Black "bob_knight"]
[Result "1-0"]
[ECO "C50"]
[ECOUrl "https://www.chess.com/openings/Italian-Game"]

1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. d3 Nf6 1-0
"""

SAMPLE_LOSS_PGN = """[Event "Live Chess"]
[Site "Chess.com"]
[Date "2026.01.16"]
[White "carol_rook"]
[Black "alice_chess"]
[Result "1-0"]
[ECO "B20"]
[ECOUrl "https://www.chess.com/openings/Sicilian-Defense"]

1. e4 c5 2. Nf3 d6 3. d4 cxd4 1-0
"""

SAMPLE_DRAW_PGN = """[Event "Live Chess"]
[Site "Chess.com"]
[Date "2026.02.02"]
[White "alice_chess"]
[Black "dave_bishop"]
[Result "1/2-1/2"]
[ECO "D00"]
[ECOUrl "https://www.chess.com/openings/Queens-Pawn-Opening"]

1. d4 d5 2. Bf4 Bf5 1/2-1/2
"""


def make_game_payload(
    *,
    url: str = "https://www.chess.com/game/live/100001",
    uuid: str = "11111111-2222-3333-4444-555555555555",
    white_user: str = "alice_chess",
    white_rating: int = 1250,
    white_result: str = "win",
    black_user: str = "bob_knight",
    black_rating: int = 1240,
    black_result: str = "resigned",
    pgn: str = SAMPLE_WIN_PGN,
    rules: str = "chess",
    time_class: str = "rapid",
    time_control: str = "600",
    rated: bool = True,
    end_time: int = 1768478400,
    eco: str = "https://www.chess.com/openings/Italian-Game",
) -> dict[str, Any]:
    return {
        "url": url,
        "uuid": uuid,
        "pgn": pgn,
        "rules": rules,
        "time_class": time_class,
        "time_control": time_control,
        "rated": rated,
        "end_time": end_time,
        "eco": eco,
        "white": {
            "username": white_user,
            "rating": white_rating,
            "result": white_result,
        },
        "black": {
            "username": black_user,
            "rating": black_rating,
            "result": black_result,
        },
    }
