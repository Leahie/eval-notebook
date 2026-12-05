"""Dataset score = share of tasks whose DoubleRead grader passed end to end."""


def compute(rewards):
    rewards = [float(r or 0) for r in rewards]
    return sum(rewards) / len(rewards) if rewards else 0.0
