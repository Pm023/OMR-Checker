from dataclasses import dataclass, asdict
from typing import List, Dict, Tuple


@dataclass
class Layout:
    aligned_w: int
    aligned_h: int
    total_questions: int
    options: str
    roll_digits: int

    # normalized regions (still useful for cropping)
    answers_region: Tuple[float, float, float, float]
    roll_region: Tuple[float, float, float, float]

    # exact centers in aligned pixels
    answer_centers: List[List[Tuple[float, float]]]  # [q][opt] -> (x,y)
    roll_centers: List[List[Tuple[float, float]]]    # [digit_pos][row_0_9] -> (x,y)
    bubble_radius_px: float

    def to_dict(self) -> Dict:
        return asdict(self)