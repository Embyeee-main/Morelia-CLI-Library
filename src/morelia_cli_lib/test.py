class Test:
    def __init__(self) -> None:
        self.test = 10
        self.foo = 20
        self.bar = 30

test = Test()

for key, value in list(test.__dict__.items())[1:]:
    print(f"{key} = {value}")

