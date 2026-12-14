"""Counting formulas, written with recursive definitions."""
from functools import lru_cache


def factorial(n):
    """0! = 1, and n! = n * (n - 1)!"""
    return 1 if n == 0 else n * factorial(n - 1)


@lru_cache(maxsize=None)  # remembers answers so they aren't recomputed
def combination(n, r):
    """Pascal's rule: C(n, r) = C(n-1, r-1) + C(n-1, r)"""
    if r > n:
        return 0
    if r == 0 or r == n:
        return 1
    return combination(n - 1, r - 1) + combination(n - 1, r)


def permutation(n, r):
    """P(n, r) = n! / (n - r)!"""
    return 0 if r > n else factorial(n) // factorial(n - r)


def list_combinations(items, r):
    """Yields every group of r items (order does not matter)."""
    if r == 0:
        yield []
    elif len(items) >= r:
        first, rest = items[0], items[1:]
        for group in list_combinations(rest, r - 1):   # groups with the first item
            yield [first] + group
        yield from list_combinations(rest, r)          # groups without it


def list_permutations(items, r):
    """Yields every ordering of r items (order matters)."""
    if r == 0:
        yield []
        return
    for i, item in enumerate(items):
        for others in list_permutations(items[:i] + items[i + 1:], r - 1):
            yield [item] + others

def count_options(choices):
    """Fundamental Counting Principle, written recursively:
    n1 x n2 x ... x nk = n1 x (n2 x ... x nk), and an empty list gives 1."""
    return 1 if not choices else choices[0] * count_options(choices[1:])
