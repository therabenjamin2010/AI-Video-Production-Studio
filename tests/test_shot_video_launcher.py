import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from production.shot_video_launcher import prepare_shot_video_jobs


class ShotVideoLauncherTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / 'storyboard').mkdir()
        (self.root / 'build').mkdir()
        (self.root / 'workflows').mkdir()
        (self.root / 'workflows/wan-api.json').write_text(json.dumps({'workflow': {'1': {'inputs': {'image': ''}}}, 'bindings': {'reference_image_filename': '1.inputs.image'}}))
        (self.root / 'storyboard/shots.json').write_text(json.dumps({'shots': [
            {'shot_id': 'shot-01', 'project_id': 'film', 'scene_id': 'scene-01',
             'duration_seconds': 4, 'visual_action': 'A woman walks through rain',
             'camera': {'shot_size': 'medium', 'angle': 'eye-level', 'movement': 'tracking'},
             'continuity': {'character_ids': ['hero']},
             'generation': {'video_prompt': 'A woman walks slowly through rain',
                            'negative_prompt': 'flicker', 'seed': 11}}
        ]}))
        (self.root / 'build/shot_reference_map.json').write_text(json.dumps({
            'reference_map': {'shot-01': 'shot-01.png'}
        }))

    def tearDown(self):
        self.temp.cleanup()

    @patch('production.shot_video_launcher.prepare_generation_job')
    def test_prepares_video_job_with_transferred_shot_reference(self, prepare):
        prepare.side_effect = lambda root, payload: {'job': {
            'job_id': payload['job_id'], 'status': 'awaiting_approval'}}
        result = prepare_shot_video_jobs(self.root, {
            'model_path': 'models/wan.safetensors',
            'workflow_template_path': 'workflows/wan-api.json',
            'server': 'http://127.0.0.1:8188',
            'job_prefix': 'film', 'width': 832, 'height': 480, 'fps': 16})
        self.assertEqual(result['prepared_count'], 1)
        self.assertFalse(result['generation_started'])
        payload = prepare.call_args.args[1]
        self.assertEqual(payload['engine'], 'video')
        self.assertEqual(payload['shot_metadata']['reference_image_filename'], 'shot-01.png')
        self.assertEqual(payload['duration_seconds'], 4)
        self.assertEqual(payload['fps'], 16)
        self.assertIn('Camera direction: medium, eye-level, tracking.', payload['prompt'])

    @patch('production.shot_video_launcher.prepare_generation_job')
    def test_persists_selected_master_reference_asset_id(self, prepare):
        prepare.side_effect = lambda root, payload: {'job': {
            'job_id': payload['job_id'], 'status': 'awaiting_approval'}}
        (self.root / 'build/shot_reference_map.json').write_text(json.dumps({
            'reference_map': {'hero': 'hero-master.png'}
        }))
        shots = json.loads((self.root / 'storyboard/shots.json').read_text())
        shots['shots'][0]['generation']['reference_asset_ids'] = ['hero']
        (self.root / 'storyboard/shots.json').write_text(json.dumps(shots))
        prepare_shot_video_jobs(self.root, {
            'model_path': 'models/wan.safetensors',
            'workflow_template_path': 'workflows/wan-api.json'})
        metadata = prepare.call_args.args[1]['shot_metadata']
        self.assertEqual(metadata['reference_image_filename'], 'hero-master.png')
        self.assertEqual(metadata['selected_reference_asset_id'], 'hero')
        self.assertEqual(metadata['reference_asset_ids'], ['hero'])

    def test_requires_reference_map_before_preparing_video(self):
        (self.root / 'build/shot_reference_map.json').unlink()
        with self.assertRaisesRegex(FileNotFoundError, 'transfer verified shot images'):
            prepare_shot_video_jobs(self.root, {})

    def test_rejects_empty_reference_map(self):
        (self.root / 'build/shot_reference_map.json').write_text(json.dumps({'reference_map': {}}))
        with self.assertRaisesRegex(ValueError, 'contains no transferred'):
            prepare_shot_video_jobs(self.root, {})

    @patch('production.shot_video_launcher.prepare_generation_job')
    def test_blender_mp4_previews_are_validated_but_remain_review_only(self, prepare):
        prepare.side_effect = lambda root, payload: {'job': {
            'job_id': payload['job_id'], 'status': 'awaiting_approval'}}
        preview = self.root / 'build/camera-preview.mp4'
        preview.write_bytes(b'\\x00\\x00\\x00\\x18ftypisom\\x00\\x00')
        report = {
            'project_id': 'film', 'render_type': '3d_reference_stills',
            'results': [{
                'shot_id': 'shot-01', 'camera_animation_preview': {
                    'status': 'rendered', 'output': 'build/camera-preview.mp4'},
                'character_animation_preview': {'status': 'not_available', 'output': None},
            }],
        }
        (self.root / 'build/blender-render-manifest.json').write_text(json.dumps(report))
        result = prepare_shot_video_jobs(self.root, {
            'model_path': 'models/wan.safetensors',
            'workflow_template_path': 'workflows/wan-api.json',
            'use_blender_previews_as_reference': True,
            'blender_preview_manifest_path': 'build/blender-render-manifest.json',
        })
        self.assertEqual(result['blender_preview_handoff']['status'],
                         'review_only_unsupported_video_reference')
        self.assertEqual(result['blender_preview_handoff']['preview_count'], 1)
        metadata = prepare.call_args.args[1]['shot_metadata']['blender_preview_handoff']
        self.assertEqual(metadata['previews'][0]['kind'], 'camera')
        self.assertFalse(metadata['previews'][0]['reference_compatible'])
        self.assertEqual(metadata['generation_input'], 'existing_reference_image')
        self.assertEqual(prepare.call_args.args[1]['shot_metadata']['reference_image_filename'], 'shot-01.png')
        self.assertFalse(result['generation_started'])

    def test_blender_preview_handoff_requires_explicit_opt_in_and_manifest(self):
        with self.assertRaisesRegex(ValueError, 'manifest_path is required'):
            prepare_shot_video_jobs(self.root, {
                'workflow_template_path': 'workflows/wan-api.json',
                'use_blender_previews_as_reference': True,
            })

    def test_blender_preview_handoff_rejects_path_escape_and_invalid_mp4(self):
        report = {
            'project_id': 'film', 'render_type': '3d_reference_stills',
            'results': [{'shot_id': 'shot-01', 'camera_animation_preview': {
                'status': 'rendered', 'output': '../outside.mp4'}}],
        }
        (self.root / 'build/blender-render-manifest.json').write_text(json.dumps(report))
        with self.assertRaisesRegex(ValueError, 'escapes the project'):
            prepare_shot_video_jobs(self.root, {
                'workflow_template_path': 'workflows/wan-api.json',
                'use_blender_previews_as_reference': True,
                'blender_preview_manifest_path': 'build/blender-render-manifest.json',
            })


if __name__ == '__main__':
    unittest.main()
