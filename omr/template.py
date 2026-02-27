from dataclasses import dataclass


@dataclass
class OMRTemplate:
    total_questions: int
    options: str = "ABCD"
    roll_digits: int = 6

    # normalized regions on aligned 1200x1700 canvas
    answers_region: tuple[float, float, float, float] = (0.075, 0.190, 0.610, 0.930)
    roll_region: tuple[float, float, float, float] = (0.655, 0.200, 0.945, 0.520)