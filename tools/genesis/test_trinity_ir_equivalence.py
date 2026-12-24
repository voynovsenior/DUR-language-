import unittest
import itertools
import trinity_ir_equivalence as s

class RestrictedIdentityTests(unittest.TestCase):
    def test_mathematical_neutral_identities_preserve_all_traps(self):
        positive=[p for p in s.pairs() if p.proved]
        self.assertEqual(len(positive),56)
        for p in positive:
            for a in itertools.product(s.EDGES,repeat=2):
                self.assertEqual(s.expected(p.before,a),s.expected(p.after,a),(p.name,a))

    def test_trap_order_and_mutant_unsafe_rewrites(self):
        cases={p.name:p for p in s.pairs()}
        def sides(name,args):
            p=cases[name];return s.expected(p.before,args),s.expected(p.after,args)
        self.assertEqual(sides('eraseproduct',(1,0)),({'trap':'division_by_zero'},{'value':'0'}))
        self.assertEqual(sides('erasesubtract',(s.t.MAX,0)),({'trap':'i64_overflow'},{'value':'0'}))
        self.assertEqual(sides('swaptraporder',(s.t.MAX,0)),({'trap':'i64_overflow'},{'trap':'division_by_zero'}))
        self.assertEqual(sides('invalidshift',(0,1)),({'trap':'invalid_shift'},{'value':'0'}))
        for name in ('unsupportedcommute','unsupportedzero'):
            for a in itertools.product(s.EDGES,repeat=2):
                before,after=sides(name,a);self.assertEqual(before,after)

    def test_corpus_bound(self):
        ps=s.pairs()
        self.assertEqual(len(ps),65)
        self.assertEqual(len({p.name for p in ps}),65)
        self.assertTrue(all('proof' not in p.name for p in ps))
        self.assertEqual(len(ps)*len(s.EDGES)**2,3185)

if __name__=='__main__':unittest.main()
