"""Offline regression of the local workbench. Isolated temporary areas, synthetic data, no real projects."""
import argparse
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import workbench_runtime as w
import workbench_install as edition
import workbench_personal as personal
import workbench_tools as tools
import workbench_packages as packages
import workbench_mounts as mounts
import workbench_vault as vault
import workbench_server as server

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'channels/stable/skills/letsgal-authoring/scripts'))
import edit_guard as guard
import kit_probe as probe


def guide(version='1',body='sample',name='mini'):
    import json
    row=dict(section='skills',id=name,version=version,revision='a',title='Sample',summary='Guide',
             status='available',enabled=True,wiki_visible=True,documents=[dict(id='index',title='Intro',html='<p>'+body+'</p>')])
    row['uid']='ext-'+w.sha(json.dumps(['skills',name,version,'a']).encode())[:16]
    return row


def library(*items):
    return dict(schema=2,kind='letsgal-wiki-library',items=list(items))


class Temp(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix='lg-check-')
        self.addCleanup(temp.cleanup)
        self.home=Path(temp.name)/'area'

    def put(self,k,v):
        p=self.home/k
        p.parent.mkdir(parents=True,exist_ok=True)
        p.write_bytes(v if isinstance(v,bytes) else w.encode(v))
        return p

    def record(self,key,**values):
        s=tools.profile(self.home,key)
        status,result=tools.store(self.home,key,dict(expected=s['fingerprint'],value={**s['value'],**values}))
        self.assertEqual(status,200)
        return result

    def act(self,action,**body):
        return vault.action(self.home,dict(action=action,**body))


class InstallationReadback(Temp):
    def batch(self):
        files={self.home/'workbench'/('file-%02d'%i):str(i).encode() for i in range(15)}
        files[self.home/'workbench/current/edition.json']=b'new-receipt'
        return files

    def test_all_setup_reads_finish_before_receipt(self):
        writes=self.batch()
        marker=next(reversed(writes))
        verified=[]
        check=w.verify_output
        def inspect(path,data):
            check(path,data)
            if path!=marker:self.assertFalse(marker.exists())
            verified.append(path)
        with patch.object(w,'verify_output',inspect):
            result=w.commit_files(self.home,writes,'workbench-setup')
        self.assertCountEqual(verified,writes)
        self.assertEqual(verified[-1],marker)
        self.assertEqual(result['changed'],len(writes))

    def test_late_readback_failure_restores_prior_state(self):
        writes=self.batch()
        first=self.put('workbench/file-00',b'old')
        marker=self.put('workbench/current/edition.json',b'old-receipt')
        check=w.verify_output
        def fail(path,data):
            if path.name=='file-14':raise ValueError('synthetic verification failure')
            check(path,data)
        with patch.object(w,'verify_output',fail):
            with self.assertRaisesRegex(ValueError,'synthetic verification failure'):
                w.commit_files(self.home,writes,'workbench-setup')
        self.assertEqual({p:p.read_bytes() for p in writes if p.exists()},{first:b'old',marker:b'old-receipt'})
        self.assertFalse(any(self.home.rglob('*.tmp')))

    def test_mid_install_edit_cannot_be_overwritten(self):
        writes=self.batch()
        edited=self.put('workbench/file-12',b'old')
        replace=w.os.replace
        def update(tmp,target):
            replace(tmp,target)
            if target.name=='file-00':edited.write_bytes(b'new user data')
        with patch.object(w.os,'replace',update):
            with self.assertRaisesRegex(ValueError,'File changed during operation'):
                w.commit_files(self.home,writes,'workbench-setup')
        self.assertEqual({p:p.read_bytes() for p in writes if p.exists()},{edited:b'new user data'})

    def test_reparse_parent_of_missing_output_is_checked(self):
        from types import SimpleNamespace
        old=Path.lstat
        self.home.mkdir()
        def guarded(p):
            if p==self.home:return SimpleNamespace(st_mode=0,st_file_attributes=0x400)
            return old(p)
        with patch.object(Path,'lstat',guarded):
            with self.assertRaisesRegex(ValueError,'Linked paths'):
                w.relative(self.home,'new/file')

    def isolated_gate(self,channel,version,other):
        import json, subprocess
        script=ROOT/'channels'/channel/'skills/letsgal-authoring/scripts/inspect_version.py'
        for value,code in [(version,0),(other,2)]:
            result=subprocess.run([sys.executable,'-I','-B','-X','utf8',str(script),'--studio-version',value,
                         '--project-version',value,'--gate'],cwd=self.home.parent,capture_output=True,timeout=20)
            self.assertEqual(result.returncode,code)
            data=json.loads(result.stdout)
            self.assertEqual(data['skill_channel'],channel)
            self.assertEqual(data['operation_gate']['state']=='matched',code==0)

    def test_stable_isolated(self):
        self.isolated_gate('stable','3.5.0','2.9.0-beta.1')

    def test_beta_isolated(self):
        self.isolated_gate('beta','2.9.0-beta.1','3.5.0')


class Recovery(Temp):
    def setUp(self):
        super().setUp()
        w.setup(ROOT,self.home)

    def test_repeat_no_writes(self):
        self.assertEqual(w.setup(ROOT,self.home)['write']['changed'],0)
        self.assertEqual(w.refresh(self.home)['write']['changed'],0)

    def test_protected_files_and_references(self):
        approved=edition.compatibility(self.home)
        self.assertTrue(any(p.suffix=='.txt' for p in approved))
        for path in approved:path.write_bytes(b'old')
        w.refresh(self.home)
        for path,data in approved.items():self.assertEqual(path.read_bytes(),data)

    def test_older_same_channel_blocked(self):
        n=self.home/edition.MARKER
        original=w.read_json(n)
        for version,revision in [('999.0.0','release'),(original['version'],'99990101-new-preview.23')]:
            if 'preview.' not in original['revision'] and version==original['version']:continue
            self.put(edition.MARKER,{**original,'version':version,'revision':revision})
            before=w.file_map(self.home)
            with self.assertRaisesRegex(ValueError,'downgrade'):w.setup(ROOT,self.home)
            self.assertEqual(before,w.file_map(self.home))

    def test_unknown_entry_preserved(self):
        path=self.put('Open-Workbench.cmd',b'local edit')
        with self.assertRaisesRegex(ValueError,'launcher changed'):w.setup(ROOT,self.home)
        self.assertEqual(path.read_bytes(),b'local edit')

    def test_corrupt_protected_document(self):
        path=next((self.home/'workbench/current/documents').glob('*.txt'))
        path.write_bytes(b'unexpected')
        with self.assertRaisesRegex(ValueError,'reference document changed'):w.refresh(self.home)
        self.assertEqual(path.read_bytes(),b'unexpected')

    def test_public_clean(self):
        self.put('preferences/user.md',b'SAMPLE-PRIVATE')
        mounts.mount(self.home,library(guide(body='SAMPLE-EXTRA')))
        self.assertIn(b'SAMPLE-PRIVATE',(self.home/'workbench/MANUAL.html').read_bytes())
        data=server.public_page(self.home)
        for fragment in [b'SAMPLE-PRIVATE',b'SAMPLE-EXTRA',self.home.as_uri().encode()]:
            self.assertNotIn(fragment,data)

    def test_read_failure_isolated(self):
        self.put('workbench/libraries/damaged.json',b'{')
        report=mounts.mount(self.home,library(guide()))
        self.assertEqual(report['documents'],4)
        self.assertEqual(report['issues'],[dict(key='libraries/damaged.json',reason='format',version='')])
        with self.assertRaises(ValueError):packages.library(self.home)
        self.assertEqual((self.home/'workbench/libraries/damaged.json').read_bytes(),b'{')

    def test_reserved_broken_plugin_is_not_shadowed(self):
        self.put('workbench/packages/plugin-guide/mini/state.json',b'{')
        self.assertEqual(mounts.mount(self.home,library(guide()))['added'],0)
        plan=self.act('preview',library=library(guide()))
        self.assertEqual(plan['items'][0]['status'],'protected')
        self.assertFalse((self.home/'workbench/libraries').exists())

    def test_shelf_compare_hide_and_reopen(self):
        rows=[guide(),guide('2','revised')]
        mounts.mount(self.home,library(*rows))
        state=vault.inventory(self.home)
        a,b=[x['uid'] for x in rows]
        args=dict(uid=a,expected=state['fingerprint'])
        self.assertEqual(self.act('compare',**args,other=b)['diff'][0]['change'],'changed')
        before=w.file_map(self.home/'workbench/libraries')
        self.act('toggle',**args)
        self.assertEqual(w.refresh(self.home)['documents'],4)
        self.assertEqual(w.setup(ROOT,self.home)['documents'],4)
        with self.assertRaises(packages.Conflict):self.act('toggle',**args)
        self.act('toggle',uid=a,expected=vault.inventory(self.home)['fingerprint'])
        self.assertEqual(w.refresh(self.home)['documents'],5)
        self.assertEqual(before,w.file_map(self.home/'workbench/libraries'))

    def test_replace_requires_current_preview(self):
        mounts.mount(self.home,library(guide()))
        target=library(guide(body='new'))
        expected=self.act('preview',library=target)['expected']
        other=library(guide(body='intermediate'))
        self.act('restore',library=other,expected=self.act('preview',library=other)['expected'])
        with self.assertRaises(packages.Conflict):self.act('restore',library=target,expected=expected)
        self.assertIn(b'intermediate',(self.home/'workbench/MANUAL.html').read_bytes())
        self.assertTrue(self.act('restore',library=target,expected=self.act('preview',library=target)['expected'])['backup'])

    def test_bad_navigation_refused_before_mount(self):
        for row in [dict(guide(),navigation=None),dict(guide(),navigation=dict(start='missing'))]:
            with self.assertRaises(ValueError):mounts.mount(self.home,library(row))
        self.assertEqual(w.refresh(self.home)['documents'],3)

    def test_migration_noop_preserves_original_encoding(self):
        self.put(personal.STATE,b'\xef\xbb\xbf'+w.encode(personal.state(self.home)).replace(b'\n',b'\r\n'))
        self.put('preferences/guide.md',b'\xef\xbb\xbf# Demo\r\n')
        before=w.file_map(self.home/'preferences')
        keys=['personal','guide']
        body=dict(keys=keys,transfer=self.act('export',keys=keys))
        plan=self.act('preview',**body)
        self.assertTrue(all(i['status']=='same' for i in plan['items']))
        self.assertEqual(self.act('restore',expected=plan['expected'],**body)['changed'],0)
        self.assertEqual(w.file_map(self.home/'preferences'),before)

    def test_migration_minimal_selection(self):
        self.record('reader',font=19)
        self.record('drafts',items=[dict(task=1,text='not included',time=1234)])
        self.put('preferences/user.md',b'private data')
        small=self.act('export',keys=['reader'])
        self.assertEqual(set(small['parts']),{'reader'})
        other=self.home.parent/'second'
        w.setup(ROOT,other)
        before=w.file_map(other/'preferences')
        preview=vault.action(other,dict(action='preview',transfer=small,keys=['reader']))
        vault.action(other,dict(action='restore',transfer=small,keys=['reader'],expected=preview['expected']))
        self.assertEqual(tools.profile(other,'reader')['value']['font'],19)
        self.assertEqual(before,w.file_map(other/'preferences'))
        self.assertFalse((other/'workbench/drafts.json').exists())

    def test_transfer_changes_and_invalid_destinations_rejected(self):
        self.record('reader',font=18)
        v=self.act('export',keys=['reader'])
        v['parts']['reader']['data']['font']=20
        before=w.file_map(self.home)
        for invalid in [v,vault.envelope({'../outside':'data'}),vault.envelope({'activity':'record'}),
                        vault.envelope({'drafts':dict(items=[dict(task=0,text='x',time=1,access=True)])})]:
            with self.assertRaises(ValueError):self.act('inspect',transfer=invalid)
        self.assertEqual(before,w.file_map(self.home))

    def test_restore_history_and_detect_damaged_backup(self):
        self.record('reader',font=18)
        self.record('reader',font=20)
        entry=vault.center(self.home)['backups'][0]['id']
        job=dict(keys=['reader'],backup=entry)
        self.act('restore',expected=self.act('preview',**job)['expected'],**job)
        self.assertEqual(tools.profile(self.home,'reader')['value']['font'],18)
        self.put('backups/'+entry+'/workbench/reader.json',b'{}')
        with self.assertRaises(ValueError):self.act('preview',**job)
        self.assertGreater(vault.center(self.home)['invalid'],0)

    def test_foreign_backup_not_imported_or_reported_corrupt(self):
        self.put('backups/20260406-011203-1234abcd-other/payload/note.txt',b'plugin')
        state=vault.center(self.home)
        self.assertEqual((state['invalid'],state['other']),(0,1))

    def test_partial_broken_personal_no_seeding_over_error(self):
        path=self.put('preferences/user.md',bytes([255,254,255]))
        (self.home/'preferences/guide.md').unlink()
        result=w.setup(ROOT,self.home)
        self.assertTrue(result['issues'])
        self.assertEqual(result['documents'],0)
        self.assertEqual(path.read_bytes(),bytes([255,254,255]))
        self.assertFalse((self.home/'preferences/guide.md').exists())

    def test_status_after_bad_runtime(self):
        self.put('workbench/current/probe/kit_probe.py',b'# edited')
        state=tools.diagnostics(self.home)
        self.assertEqual(state['review'],'unknown')
        self.assertTrue(state['issues'])
        with self.assertRaises(ValueError):tools.probe(self.home)

    def test_conflicting_reader_update(self):
        self.record('reader',font=20)
        status,current=tools.store(self.home,'reader',dict(value=tools.DEFAULTS['reader'],expected='new'))
        self.assertEqual((status,current['value']['font']),(409,20))

    def test_recent_snapshots_bounded(self):
        self.record('reader',font=17)
        for n in range(6):self.record('reader',recent=[dict(anchor='wiki02',ratio=n*1000)])
        self.assertEqual(len(list((self.home/'backups').glob('*-reader-progress'))),1)
        self.record('reader',favorites=[dict(anchor='wiki02',ratio=0)])
        self.assertEqual(len(list((self.home/'backups').glob('*-reader'))),2)

    def test_reader_special_anchors_and_confidential_fields(self):
        self.record('reader',favorites=[dict(anchor='wiki04--读档',ratio=123)])
        for key,value in [('font',99),('remember',1),('recent',[dict(anchor='file/path',ratio=0)]),
                          ('favorites',[dict(anchor='wiki03',ratio=-1)])]:
            with self.assertRaises(ValueError):self.record('reader',**{key:value})

    def test_failed_restore_rolls_back(self):
        data=vault.envelope({'guide':'replacement','memory':'new memory'})
        request=dict(keys=['guide','memory'],transfer=data)
        expected=self.act('preview',**request)['expected']
        old=w.file_map(self.home/'preferences')
        replace=w.os.replace
        def fail(source,target):
            if target.name=='memory.md':raise OSError('synthetic failure')
            replace(source,target)
        with patch.object(w.os,'replace',fail):
            with self.assertRaises(OSError):self.act('restore',expected=expected,**request)
        self.assertEqual(w.file_map(self.home/'preferences'),old)


class Handoffs(Temp):
    def setUp(self):
        super().setUp()
        self.defaults=dict(area=self.home,project='demo',scope='story/c/main',lease=self.home.parent/'lease',
            now=self.put('source.json',dict(text='private-sample')),revision='rev-1',
            plan=self.put('planned.json',dict(text='edited-sample')),label='Review',note='Verify first',
            ttl=30,task=None,reviewed=False)

    def run_step(self,action,clock=100,**kw):
        return guard.operate(argparse.Namespace(action=action,**{**self.defaults,**kw}),clock=clock)

    def test_expiry_is_not_authorization(self):
        name=self.run_step('claim')['task']
        self.assertEqual(self.run_step('claim',150,scope='STORY/C')['status'],'conflict')
        self.assertTrue(tools.activity(self.home)['tasks'][0]['expired'])
        with self.assertRaisesRegex(guard.Stop,'INACTIVE'):self.run_step('renew',150)
        with self.assertRaisesRegex(guard.Stop,'HISTORY'):self.run_step('resume',150,task=name)
        self.assertEqual(self.run_step('resume',150,task=name,reviewed=True,lease=self.home.parent/'new')['phase'],'claimed')
        with self.assertRaisesRegex(guard.Stop,'LEASE'):self.run_step('hold',151)

    def test_locate_reordered_outline_without_writing(self):
        task=self.run_step('claim')['task']
        source=self.put('outline.json',dict(chapters=[dict(id='b',fragments=[]),
            dict(id='c',fragments=[dict(id='sub'),dict(id='main')])]))
        before=w.file_map(self.home)
        result=self.run_step('locate',task=task,index=source,scope=None)
        self.assertEqual(result,dict(status='located',chapter_index=1,fragment_index=1))
        self.assertEqual(before,w.file_map(self.home))
        with self.assertRaises(guard.Stop):self.run_step('locate',task=task,index=source,project='other')

    def test_locate_index_ambiguous_or_absent(self):
        task=self.run_step('claim')['task']
        for keys in [['ui/a'],['story/c/main','STORY/C/MAIN']]:
            source=self.put('index.json',dict(scopes=keys))
            with self.assertRaisesRegex(guard.Stop,'NO_UNIQUE'):
                self.run_step('locate',task=task,index=source)
        self.assertEqual(self.run_step('locate',task=task,index=self.put('index.json',dict(scopes=['ui/a','story/c/main'])))['scope_index'],1)

    def test_locate_whole_project_does_not_grant_access(self):
        task=self.run_step('claim',scope='*')['task']
        self.assertEqual(self.run_step('locate',task=task,index=None)['scope'],'whole-project')
        self.assertEqual(self.run_step('claim')['status'],'conflict')

    def test_uncertain_plan_never_repeats(self):
        job=self.run_step('claim')['task']
        self.run_step('prepare')
        with self.assertRaisesRegex(guard.Stop,'UNCERTAIN'):self.run_step('prepare')
        with self.assertRaisesRegex(guard.Stop,'NO_REPLAY'):self.run_step('resume',200,task=job,reviewed=True)
        result=self.run_step('inspect',200,task=job,now=self.defaults['plan'])
        self.assertEqual(result['comparison'],'already-applied')
        self.assertEqual(self.run_step('settle',201,task=job,now=self.defaults['plan'])['phase'],'verified')

    def test_concurrent_different_scopes(self):
        self.run_step('claim')
        self.assertEqual(self.run_step('status',scope='story/c/main/1')['status'],'occupied')
        self.assertEqual(self.run_step('status',scope='story/c/other')['status'],'free')
        self.assertEqual(self.run_step('status',project='other')['status'],'free')
        self.assertEqual(self.run_step('status',scope='*')['status'],'occupied')
        self.assertEqual(self.run_step('status',project='DEMO')['status'],'occupied')

    def test_public_handoff_fields(self):
        self.run_step('claim')
        self.run_step('hold')
        row=tools.activity(self.home)['tasks'][0]
        self.assertEqual(row['phase'],'held')
        self.assertEqual(set(row),{'id','project','phase','updated','label','note','expired'})
        self.assertNotIn(b'private-sample',w.encode(row))
        self.assertNotIn(b'private-sample',next((self.home/'activity').rglob('*.json')).read_bytes())

    def test_untrusted_record_never_releases(self):
        self.run_step('claim')
        file=next((self.home/'activity').rglob('*.json'))
        file.write_bytes(b'{}')
        with self.assertRaises(guard.Stop):self.run_step('claim',300)
        self.assertEqual(tools.activity(self.home)['tasks'],[])

    def test_secrets_and_paths_excluded_from_notes(self):
        for note in ['password=example','example\nvalue','//server/location']:
            with self.assertRaisesRegex(guard.Stop,'NONPRIVATE'):self.run_step('claim',note=note)


class Detect(unittest.TestCase):
    def test_routes(self):
        for version,route in [('3.5.0','stable'),('3.0.2','stable'),('2.9.0-beta.1','beta'),
                              ('2.8.2-beta','beta'),('3.5.1-beta','unknown'),('4.0.0','unknown')]:
            result=probe.assess(dict(studio=dict(version=version)),set())
            self.assertEqual(result['route'],route)
            self.assertEqual(result['access'],'pending-or-unknown')

    def test_flags_preserve_access_boundary(self):
        state=dict(studio=dict(version='3.5.0'),connection=dict(access='read'),
            project=dict(id='target-a',userEditing=dict(editor=True)),toolGroups=dict(enabled=['story']))
        result=probe.assess(state,{'story_read','preview_capture','unrelated'},'target-b','beta')
        self.assertEqual(set(result['checks']),{'read-only','channel-mismatch','target-changed','busy-or-unsaved','preview-disabled'})
        self.assertEqual(set(result['tools']),{'story_read','preview_capture'})
        self.assertNotIn('target-a',str(result))

    def test_no_implied_model_inputs(self):
        args=argparse.Namespace(studio=False,observed=['image'])
        with patch.object(probe.media,'audio_driver',side_effect=probe.media.Stop('NOT_AVAILABLE')),patch.object(probe.media,'encoder',return_value=None):
            facts=probe.report(args)
        self.assertEqual(facts['inputs'],dict(image='reported-in-session',video='unknown',audio='unknown'))
        self.assertEqual(facts['studio'],'unchecked')
        self.assertEqual(facts['audio'],'unavailable')


@unittest.skipUnless(importlib.util.find_spec('PIL'),'Pillow is needed to prepare synthetic images')
class Comparison(Temp):
    @classmethod
    def setUpClass(cls):
        import run_creator_benchmark as bench
        import review_compare as review
        temp=tempfile.TemporaryDirectory(prefix='lg-test-media-')
        cls.addClassCleanup(temp.cleanup)
        cls.fixtures=Path(temp.name)
        cls.review=review
        bench.make_takes(cls.fixtures)

    def setUp(self):
        super().setUp()
        import shutil
        self.before=self.fixtures/'before'
        self.after=self.home/'after'
        shutil.copytree(self.fixtures/'after',self.after)
        self.doc=w.read_json(self.after/'review.json')

    def compare(self,**kw):
        self.put('after/review.json',self.doc)
        return self.review.compare(self.before,self.after,**kw)

    def test_measured_cues(self):
        result=self.compare(anchors=[(.5,.7)])
        self.assertEqual(result['status'],'review-required')
        self.assertEqual(result['onset_shift_s'],.4)
        self.assertEqual(result['before']['visual_cues'][0]['t'],.5)
        self.assertEqual(result['after']['visual_cues'][0]['t'],.7)
        self.assertEqual(result['points'][0]['offset_s'],.2)
        self.assertEqual(result['points'][0]['mean_rgb_delta'],0)
        self.assertFalse(result['points'][0]['uncertain'])

    def test_ignore_shared_audio_without_opening(self):
        self.doc['audio']['shared']=True
        (self.after/'mix.wav').unlink()
        result=self.compare()
        self.assertEqual(result['after']['audio']['status'],'shared-or-unknown-not-evaluated')
        self.assertIsNone(result['onset_shift_s'])

    def test_clock_mismatch_prevents_precise_onset(self):
        self.doc['duration']=2.4
        result=self.compare()
        self.assertEqual(result['after']['audio']['status'],'clock-mismatch')
        self.assertIsNone(result['onset_shift_s'])

    def test_corrupt_frame_blocks_comparison(self):
        self.put('after/frame-0001.jpg',b'changed')
        with self.assertRaisesRegex(self.review.Stop,'SAMPLE_CHANGED'):self.compare()

    def test_corrupt_mix_blocks_comparison(self):
        self.put('after/mix.wav',b'changed')
        with self.assertRaisesRegex(self.review.Stop,'SAMPLE_CHANGED'):self.compare()

    def test_track_metadata_must_match(self):
        self.doc['audio']['signal']=False
        with self.assertRaisesRegex(self.review.Stop,'MIX_DOES_NOT_MATCH'):self.compare()

    def test_check_project_before_media(self):
        self.doc['target_digest']='0'*64
        (self.after/'frame-0000.jpg').unlink()
        with self.assertRaisesRegex(self.review.Stop,'DIFFERENT_PROJECTS'):self.compare()

    def test_sequence_timing(self):
        self.doc['frames'][4]['t']=0
        with self.assertRaisesRegex(self.review.Stop,'OUT_OF_ORDER'):self.compare()

    def test_only_declared_frame_sequence(self):
        self.doc['frames'][1]['file']='alternate.jpg'
        with self.assertRaisesRegex(self.review.Stop,'FRAME_SEQUENCE'):self.compare()

    def test_invalid_crop(self):
        with self.assertRaisesRegex(self.review.Stop,'INVALID_REGION'):self.compare(roi=(.6,0,.2,.6))

    def test_unaligned_route(self):
        self.doc['advances']=[.2]
        result=self.compare()
        self.assertIn('ADVANCE_COUNT_DIFFERS',result['flags'])
        self.assertIn('VERIFY_ROUTE_AND_ALIGNMENT',result['flags'])

    def test_stills_and_detail_signals(self):
        from PIL import Image
        gray=self.home/'gray.png'
        Image.new('RGB',(160,90),(70,70,70)).save(gray)
        frame=self.after/'frame-0009.jpg'
        comparison=self.review.stills(gray,frame)
        self.assertTrue(comparison['gray_to_color_candidate'])
        self.assertIn('STILLS_ONLY',comparison['flags'])
        self.assertTrue(self.review.stills(frame,gray)['detail_loss_candidate'])


if __name__=='__main__':unittest.main()
