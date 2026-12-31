import sys, os, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import spaddemo as D, spadjam as J


def analyse(ev):
    j = J.Jam(); i = 0; t = 0.0; out = []
    end = ev[-1][0] + 1
    while t < end:
        while i < len(ev) and ev[i][0] <= t:
            j.hit(ev[i][0] + 5, ev[i][1], ev[i][2]); i += 1
        r = j.tick(t + 5)
        if r:
            out.append(r)
        t += 0.05
    return j, out


class Demo(unittest.TestCase):
    def test_names_and_limits(self):
        for n in D.NAMES:
            self.assertTrue(D.demo(n))
        for bad in (dict(name='x'), dict(name='groove', bpm=20), dict(name='groove', bars=2)):
            with self.assertRaises(ValueError):
                D.demo(**bad)

    def test_notes_pair_on_off(self):
        ev = D.demo('groove', bars=4)
        ns = D.notes(ev, channel=9)
        self.assertEqual(len(ns), 2 * len(ev))
        self.assertTrue(all(m[0] in (0x99, 0x89) for _, m in ns))
        self.assertEqual(D.notes([(0, 6, 100)], note_of={'KK': 36})[0][1], bytes([0x99, 36, 100]))

    def test_jam_reads_groove_and_mistakes(self):
        for name in ('groove', 'mistakes'):
            j, out = analyse(D.demo(name))
            grooves = [r for r in out if r.get('groove')]
            self.assertTrue(grooves, name)
            self.assertEqual(grooves[-1]['bpm'], 80)
            self.assertEqual(grooves[-1]['groove']['name'], 'Rock beat')
            self.assertTrue(j.take(grooves[-1]), name)

    def test_mistakes_are_marked_in_the_take(self):
        import spadtake as T
        j, out = analyse(D.demo('mistakes'))
        marked = 0
        for r in out:
            if r.get('groove') and r.get('repeats', 0) >= 2:
                tk = j.take(r)
                if tk:
                    marked += sum(sum(n['st'] != 'on' for n in ns) + len(xs) for ns, xs in (T.match_bar(tk, i) for i in range(len(tk['bars']))))
        self.assertGreater(marked, 0)


if __name__ == '__main__':
    unittest.main()
