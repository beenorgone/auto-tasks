import hashlib
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace
import time
import tempfile
import unittest
from unittest.mock import patch

import docsync_erp_queue as queue


class QueueTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.accounting = self.root / 'accounting'
        self.accounting.mkdir()
        self.state = self.root / 'state'
        self.state.mkdir()
        self.paths = {'IVAR_DATA': str(self.accounting)}
        self.config = patch.object(queue, 'workspace_paths', return_value=self.paths)
        self.config.start(); self.addCleanup(self.config.stop)
        self.source = sqlite3.connect(self.state / 'processed.db')
        self.addCleanup(self.source.close)
        self.source.executescript('CREATE TABLE processed_files (id INTEGER PRIMARY KEY, sha256 TEXT,final_path TEXT,status TEXT,processed_at TEXT DEFAULT CURRENT_TIMESTAMP);'
                                  'CREATE TABLE invoice_metadata_cache (sha256 TEXT PRIMARY KEY,is_invoice TEXT,buyer_is_ivar TEXT,seller_is_ivar TEXT,parse_source TEXT);')
        self.unc = sqlite3.connect(self.state / 'unc.db')
        self.addCleanup(self.unc.close)
        self.unc.executescript('CREATE TABLE unc_documents (id INTEGER PRIMARY KEY,doc_type TEXT,parse_status TEXT,sender_name TEXT);'
                              'CREATE TABLE unc_files(file_sha256 TEXT,document_id INTEGER);')
        self.scan()
        proof = patch.object(queue, 'company_invoice', return_value=True)
        proof.start(); self.addCleanup(proof.stop)

    def scan(self):
        queue.scan(self.root, state=self.state, paths=self.paths)

    def invoice(self, name, *, buyer='1', seller='0', source='xml', path=None):
        file = path or self.accounting / name
        file.write_bytes(('%PDF-' + name).encode())
        sha = hashlib.sha256(file.read_bytes()).hexdigest()
        self.source.execute('INSERT INTO processed_files(sha256,final_path,status) VALUES (?,?,?)',(sha,str(file),'invoice'))
        self.source.execute('INSERT OR REPLACE INTO invoice_metadata_cache VALUES (?,?,?,?,?)',(sha,'1',buyer,seller,source))
        self.source.commit()
        return sha

    def rows(self):
        with queue.database(self.root) as db:
            return [dict(r) for r in db.execute('SELECT * FROM erp_queue')]

    def test_download_invoice_is_queued_without_organizer_receipt(self):
        downloads=self.root/'Downloads';downloads.mkdir()
        original=downloads/'2802609600-C26TTB78.pdf';original.write_bytes(b'%PDF-test snapshot')
        contents=original.read_bytes()
        result=SimpleNamespace(stdout=('HOA DON GIA TRI GIA TANG\nHo ten nguoi mua hang:\n'
                    'Ten don vi: IVAR VIET NAM\nMa so thue: 0109555754\nHinh thuc thanh toan: TM/CK').encode())
        paths={**self.paths,'DOCSYNC_DOWNLOADS_SCAN':str(downloads)}
        with patch.object(queue.subprocess,'run',return_value=result),patch.object(queue.time,'time',return_value=time.time()+30):
            queue.scan_intake(self.root,paths)
            queue.scan_intake(self.root,paths)
        rows=self.rows();self.assertEqual(1,len(rows));self.assertEqual('intake',rows[0]['storage'])
        self.assertEqual('pending',rows[0]['state'])
        self.assertEqual(contents,original.read_bytes())
        original.unlink()
        with queue.source_file(rows[0],root=self.root) as stream:
            self.assertEqual(contents,stream.read())

    def test_personal_download_does_not_enter_queue(self):
        file=self.root/'personal.pdf';file.write_bytes(b'%PDF-personal')
        result=SimpleNamespace(stdout=b'HOA DON\nNguoi mua hang: PERSONAL\nMa so thue: 1234567890\nHinh thuc thanh toan: CK')
        with patch.object(queue.subprocess,'run',return_value=result),patch.object(queue,'parse_new_unc',return_value=None):
            queue.ingest_file(self.root,file,file.stat())
        self.assertEqual([],self.rows())
        self.assertTrue(file.exists())

    def test_exact_buyer_tax_not_seller_or_similar_company_name(self):
        self.assertTrue(queue.buyer_tax_matches(b'<HDon><NMua><MST>0109555754</MST></NMua></HDon>'))
        self.assertFalse(queue.buyer_tax_matches(b'<HDon><NBan><MST>0109555754</MST></NBan><NMua><MST>1234567890</MST></NMua></HDon>'))
        self.assertFalse(queue.buyer_tax_matches(b'<HDon><NMua><Ten>IVAR VIET NAM OTHER COMPANY</Ten><MST>1234567890</MST></NMua></HDon>'))
        self.assertFalse(queue.buyer_tax_matches(b'<!DOCTYPE HDon><HDon><NMua><MST>0109555754</MST></NMua></HDon>'))

    def test_pdf_tax_must_be_in_buyer_section(self):
        self.assertTrue(queue.pdf_buyer_matches('Nguoi mua hang: IVAR\nMa so thue: 0109555754\nHinh thuc thanh toan: CK'))
        self.assertFalse(queue.pdf_buyer_matches('Ma so thue: 0109555754\nNguoi mua hang: Other\nMa so thue: 1234567890\nHinh thuc thanh toan: CK'))
        self.assertFalse(queue.pdf_buyer_matches('Nguoi mua hang: IVAR FAKE\nHinh thuc thanh toan: CK'))

    def test_only_company_buyer_and_parsed_evidence(self):
        sha = self.invoice('company.pdf')
        self.invoice('personal.pdf',buyer='0')
        self.invoice('outgoing.pdf',seller='1')
        self.invoice('legacy.pdf',source='processed-db')
        self.invoice('outside.pdf',path=self.root/'outside.pdf')
        self.scan()
        self.assertEqual([sha],[r['sha256'] for r in self.rows()])
        self.scan()
        self.assertEqual(1,len(self.rows()))

    def test_unc_sender_not_beneficiary_or_filename(self):
        for i,sender in enumerate(['CONG TY TNHH TM VA DV IVAR VIET NAM','HA TRUNG KIEN','CONG TY IVAR GIA MAO']):
            file=self.accounting/f'UNC_IVAR_{i}.pdf';file.write_bytes(str(i).encode())
            sha=hashlib.sha256(file.read_bytes()).hexdigest()
            self.source.execute('INSERT INTO processed_files(sha256,final_path,status) VALUES (?,?,?)',(sha,str(file),'unc'))
            self.unc.execute('INSERT INTO unc_documents VALUES (?,?,?,?)',(i,'UNC','PARSED',sender))
            self.unc.execute('INSERT INTO unc_files VALUES (?,?)',(sha,i))
        self.source.commit();self.unc.commit();self.scan()
        self.assertEqual(1,len(self.rows()))
        self.assertEqual('unc',self.rows()[0]['kind'])

    def prepared(self):
        sha=self.invoice('company.pdf');self.scan()
        with queue.database(self.root) as db:
            db.execute("UPDATE erp_queue SET target=812,field='invoice',state='approved'")
        return sha

    def test_changed_file_blocks_review_and_upload(self):
        sha=self.prepared()
        (self.accounting/'company.pdf').write_bytes(b'personal replacement')
        with self.assertRaises(ValueError), queue.source_file(queue.get_row(self.root,sha)):
            pass

    def test_symlink_parent_is_rejected(self):
        sha=self.prepared()
        (self.accounting/'alias').symlink_to(self.accounting, target_is_directory=True)
        row=queue.get_row(self.root,sha);row['path']='alias/company.pdf'
        with self.assertRaises(ValueError),queue.source_file(row):
            pass

    def test_upload_claims_once_and_never_sends_pending(self):
        sha=self.prepared()
        with patch.object(queue.workflows,'saved_client'),patch.object(queue.intake,'run',return_value={'duplicate':False}) as send:
            queue.act(self.root,b'key',{'action':'upload','files':[sha]})
            queue.act(self.root,b'key',{'action':'upload','files':[sha]})
            self.assertEqual(1,send.call_count)
        self.assertEqual('uploaded',self.rows()[0]['state'])

    def test_invoice_field_requests_shared_erp_check_and_shows_review_link(self):
        sha=self.prepared()
        with queue.database(self.root) as db:
            db.execute("UPDATE erp_queue SET field='invoices'")
        response={'duplicate':False,'result':{'record':{'url':'https://example.test/po/812'},'ai':{'queued':True,'check':'po_invoice','note_uid':'n1'}}}
        with patch.object(queue.workflows,'saved_client') as client,patch.object(queue.intake,'run',return_value=response) as send:
            client.return_value.origin='https://example.test'
            queue.act(self.root,b'key',{'action':'upload','files':[sha]})
        args=send.call_args.args[0]
        self.assertEqual('analysis',args.ai_mode);self.assertEqual('po_invoice',args.ai_check)
        self.assertEqual('uploaded',self.rows()[0]['state'])
        self.assertEqual('https://example.test/po/812',self.rows()[0]['review_url'])
        self.assertIn('xác nhận mới cập nhật ngày',self.rows()[0]['outcome'])

    def test_existing_invoice_explicit_check_preserves_uploaded_on_preflight_error(self):
        sha=self.prepared()
        with queue.database(self.root) as db:
            db.execute("UPDATE erp_queue SET state='uploaded',field='invoices'")
        with patch.object(queue.workflows,'saved_client'),patch.object(queue.intake,'run',side_effect=queue.intake.IntakeError('Update ERP',status=412)) as send:
            queue.act(self.root,b'key',{'action':'invoice_check','files':[sha]})
        self.assertEqual('uploaded',self.rows()[0]['state'])
        self.assertEqual('po_invoice',send.call_args.args[0].ai_check)
        self.assertIn('Update ERP',self.rows()[0]['outcome'])

    def test_lost_response_is_not_automatically_retried(self):
        sha=self.prepared()
        with patch.object(queue.workflows,'saved_client'),patch.object(queue.intake,'run',side_effect=queue.intake.IntakeError('lost',status=0)) as send:
            queue.act(self.root,b'key',{'action':'upload','files':[sha]})
            queue.act(self.root,b'key',{'action':'upload','files':[sha]})
            self.assertEqual(1,send.call_count)
        self.assertEqual('uncertain',self.rows()[0]['state'])
        with self.assertRaises(ValueError):
            queue.act(self.root,b'key',{'action':'approve','files':[sha]})

    def test_batch_approval_rolls_back_when_one_file_not_assigned(self):
        sha=self.prepared();other=self.invoice('other.pdf');self.scan()
        with queue.database(self.root) as db:
            db.execute("UPDATE erp_queue SET state='pending'")
        with self.assertRaises(ValueError):
            queue.act(self.root,b'key',{'action':'approve','files':[sha,other]})
        self.assertEqual({'pending'},{r['state'] for r in self.rows()})

    def test_verify_recovers_uncertain_using_remote_field_hashes(self):
        sha=self.prepared()
        with queue.database(self.root) as db:
            db.execute("UPDATE erp_queue SET state='uncertain'")
        with patch.object(queue.workflows,'saved_client') as client:
            client.return_value.request.return_value=(200,{'record':{'type':'po','id':812},'fields':[{'key':'invoice','sha256':[sha]}]})
            queue.act(self.root,b'key',{'action':'verify','files':[sha]})
        self.assertEqual('uploaded',self.rows()[0]['state'])

    def test_verify_missing_hash_does_not_reset_recent_upload(self):
        sha=self.prepared()
        with queue.database(self.root) as db:
            db.execute("UPDATE erp_queue SET state='uploading'")
        with patch.object(queue.workflows,'saved_client') as client:
            client.return_value.request.return_value=(200,{'record':{'type':'po','id':812},'fields':[{'key':'invoice','sha256':[]}]})
            queue.act(self.root,b'key',{'action':'verify','files':[sha]})
            self.assertEqual('uploading',self.rows()[0]['state'])
            with queue.database(self.root) as db:
                db.execute('UPDATE erp_queue SET updated_at=0')
            queue.act(self.root,b'key',{'action':'verify','files':[sha]})
        self.assertEqual('error',self.rows()[0]['state'])

    def test_start_excludes_historical_receipts(self):
        self.invoice('old.pdf')
        with queue.database(self.root) as db:
            db.execute('DELETE FROM erp_queue_meta')
        self.scan()
        self.assertEqual([],self.rows())

if __name__=='__main__':
    unittest.main()
