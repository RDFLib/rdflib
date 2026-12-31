from rdflib import Graph
from rdflib.container import Alt, Bag, Seq
from rdflib.term import BNode, Literal


class TestContainer:
    def setup_method(self):
        self.g = Graph()
        self.c1 = Bag(self.g, BNode())
        self.c2 = Bag(
            self.g, BNode(), [Literal("1"), Literal("2"), Literal("3"), Literal("4")]
        )
        self.c3 = Alt(
            self.g, BNode(), [Literal("1"), Literal("2"), Literal("3"), Literal("4")]
        )
        self.c4 = Seq(
            self.g, BNode(), [Literal("1"), Literal("2"), Literal("3"), Literal("4")]
        )

    def test_a(self):
        assert len(self.c1) == 0

    def test_b(self):
        assert len(self.c2) == 4

    def _append_then_delete(self):
        self.c2.append(Literal("5"))
        del self.c2[2]

    def test_c(self):
        self._append_then_delete()
        assert len(self.c2) == 4

    def test_d(self):
        self._append_then_delete()
        assert self.c2.index(Literal("5")) == 4

    def test_e(self):
        self._append_then_delete()
        assert self.c2[2] == Literal("3")

    def test_f(self):
        self.c2[2] = Literal("9")
        assert self.c2[2] == Literal("9")

    def test_g(self):
        self.c2.clear()
        assert len(self.c2) == 0

    def _refill_bag(self):
        self.c2.clear()
        self.c2.append_multiple([Literal("80"), Literal("90")])

    def test_h(self):
        self._refill_bag()
        assert self.c2[1] == Literal("80")

    def test_i(self):
        self._refill_bag()
        assert self.c2[2] == Literal("90")

    def test_j(self):
        self._refill_bag()
        assert len(self.c2) == 2

    def test_k(self):
        self._refill_bag()
        assert self.c2.end() == 2

    def test_l(self):
        assert self.c3.anyone() in [
            Literal("1"),
            Literal("2"),
            Literal("3"),
            Literal("4"),
        ]

    def test_m(self):
        self.c4.add_at_position(3, Literal("60"))
        assert len(self.c4) == 5

    def test_n(self):
        self.c4.add_at_position(3, Literal("60"))
        assert self.c4.index(Literal("60")) == 3

    def test_o(self):
        self.c4.add_at_position(3, Literal("60"))
        assert self.c4.index(Literal("3")) == 4

    def test_p(self):
        self.c4.add_at_position(3, Literal("60"))
        assert self.c4.index(Literal("4")) == 5

    def test_q(self):
        self._refill_bag()
        assert self.c2.index(Literal("1000")) != 3

    def test_iter(self):
        self.c4.add_at_position(3, Literal("60"))
        self._refill_bag()
        assert list(self.c1) == []
        assert list(self.c2) == [Literal("80"), Literal("90")]
        assert list(self.c3) == [
            Literal("1"),
            Literal("2"),
            Literal("3"),
            Literal("4"),
        ]
        assert list(self.c4) == [
            Literal("1"),
            Literal("2"),
            Literal("60"),
            Literal("3"),
            Literal("4"),
        ]
        for item in self.c4:
            assert isinstance(item, Literal)
