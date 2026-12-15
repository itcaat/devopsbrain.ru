from random import sample


def average(values):
    return sum(values) // len(values)


print(average(sample(range(1000), 5)))
