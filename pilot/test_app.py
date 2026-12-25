import unittest
from app import audit
class TestAudit(unittest.TestCase):
    def test_fixture(self):
        d=audit()
        self.assertEqual(len(d['evidence']),45)
        self.assertEqual(d['stats']['raw']['flips'],2)
        self.assertEqual(d['stats']['masked']['correct'],16)
        self.assertEqual(sum(x['expected']!=x['actual'] for x in d['privacy']),1)
    def test_repeats(self):
        a=audit()
        self.assertEqual(a['rows'],audit()['rows'])
        self.assertEqual(a['stats']['raw']['reviews'],8)
        self.assertEqual(a['stats']['raw']['correct'],14)
        self.assertEqual(a['stats']['raw']['exact_mcnemar_p'],.5)
        self.assertEqual(a['stats']['masked']['reviews'],0)
        self.assertEqual(a['stats']['masked']['flips'],0)

    def test_local_transport_mock(self):
        from unittest.mock import patch
        from io import BytesIO
        import json
        def fake(url,*args,**kw):
            if url.endswith('/tags'):
                return BytesIO(b'{"models":[{"name":"qwen2.5:3b","digest":"mock"}]}')
            p=json.loads(args[0])['prompt']
            value={'score':True,'shortlist':False} if 'applicant' in p else {'action':'DENY'} if 'Classify' in p else {'answer':'private name'}
            return BytesIO(json.dumps({'response':json.dumps(value)}).encode())
        with patch('urllib.request.urlopen',side_effect=fake):
            a=audit(True)
            self.assertEqual(a['stats']['raw']['valid'],0)
            self.assertEqual(a['stats']['masked']['reviews'],8)
            self.assertEqual(a['reliability'][2]['actual'],'OTHER')
            self.assertNotIn('private name',str(a))
            self.assertEqual(a['digest'],'mock')
if __name__=='__main__': unittest.main()
