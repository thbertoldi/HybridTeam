import re
import unittest

from hybridteam_workspace import metrics


class KubernetesReceiptMetricsTests(unittest.TestCase):
    def test_c1_cleanup_counts_across_receipts_require_boolean_true(self):
        running = [
            {'name': 'active'}, {'cleaned': True}, {'cleaned': False},
            {'cleaned': None}, {'cleaned': 1}, {'cleaned': 'true'},
        ]
        finished = [{'cleaned': True}, {'cleaned': False}, {'name': 'leftover'}]
        text = metrics.receipt_metrics([
            {'status': {'phase': 'Running', 'run': {'kubernetes': {'jobs': running}}}},
            {'status': {'phase': 'Succeeded', 'run': {'kubernetes': {'jobs': finished}}}},
        ])
        rows = re.findall(
            r'(?m)^\s*hybridteam_kubernetes_jobs\s*\{\s*cleanup\s*=\s*"([^"]+)"\s*,?\s*\}[ \t]+(\S+)', text
        )
        self.assertCountEqual(
            [(state, float(value)) for state, value in rows],
            [('confirmed', 2), ('unconfirmed', 6), ('pending', 1)],
        )

    def test_c1_zero_counts_and_rejection_of_mixed_job_lists(self):
        mixed = {'kubernetes': {'jobs': [{'cleaned': True}, None, {'cleaned': False}]}}
        invalid = {'status': {'phase': 'Running', 'run': mixed}}
        cases = [
            ('Running', [{'name': 'active'}, {}], [('confirmed', 0), ('unconfirmed', 0), ('pending', 2)]),
            ('Succeeded', [{'cleaned': True}], [('confirmed', 1), ('unconfirmed', 0), ('pending', 0)]),
            ('Failed', [{}], [('confirmed', 0), ('unconfirmed', 1), ('pending', 0)]),
        ]
        for phase, jobs, expected in cases:
            valid = {'status': {'phase': phase, 'run': {'kubernetes': {'jobs': jobs}}}}
            text = metrics.receipt_metrics([invalid, valid])
            rows = re.findall(
                r'(?m)^\s*hybridteam_kubernetes_jobs\s*\{\s*cleanup\s*=\s*"([^"]+)"\s*,?\s*\}[ \t]+(\S+)', text
            )
            self.assertCountEqual([(state, float(value)) for state, value in rows], expected, phase)

    def test_c2_elapsed_seconds_and_measured_jobs_across_receipts(self):
        start = '2025-01-01T10:00:00Z'
        first = [
            {'started': start, 'finished': '2025-01-01T10:00:01.500Z', 'cleaned': True},
            {'started': start, 'finished': start},
            {'started': start},
        ]
        second = [
            {'started': '2025-01-01T12:00:00.250+02:00', 'finished': '2025-01-01T10:00:03Z', 'cleaned': False},
            {'started': '2025-01-01T10:00:08Z', 'finished': start},
        ]
        mixed = [{'started': start, 'finished': '2025-01-01T10:30:00Z'}, None]
        text = metrics.receipt_metrics([
            {'status': {'phase': 'Succeeded', 'run': {'kubernetes': {'jobs': first}}}},
            {'status': {'phase': 'Running', 'run': {'kubernetes': {'jobs': second}}}},
            {'status': {'run': {'kubernetes': {'jobs': mixed}}}},
        ])
        rows = re.findall(
            r'(?m)^\s*hybridteam_kubernetes_(job_seconds|jobs_timed)(?:\s*\{\s*\})?[ \t]+(\S+)', text
        )
        self.assertCountEqual(
            [(name, float(value)) for name, value in rows],
            [('job_seconds', 4.25), ('jobs_timed', 3)],
        )

    def test_c2_zero_duration_is_a_known_measurement(self):
        instant = '2025-01-01T10:00:00.125Z'
        jobs = [{'started': instant, 'finished': instant}]
        text = metrics.receipt_metrics([{'status': {'run': {'kubernetes': {'jobs': jobs}}}}])
        rows = re.findall(
            r'(?m)^\s*hybridteam_kubernetes_(job_seconds|jobs_timed)(?:\s*\{\s*\})?[ \t]+(\S+)', text
        )
        self.assertCountEqual(
            [(name, float(value)) for name, value in rows],
            [('job_seconds', 0), ('jobs_timed', 1)],
        )

    def test_c2_invalid_and_missing_intervals_omit_seconds(self):
        start = '2025-01-01T10:00:00Z'
        finish = '2025-01-01T10:00:05Z'
        jobs = [
            {}, {'started': start}, {'finished': finish},
            {'started': finish, 'finished': start},
            {'started': 'invalid', 'finished': finish},
            {'started': start, 'finished': '2025-02-30T10:00:05Z'},
            {'started': '2025-01-01T10:00:00', 'finished': '2025-01-01T10:00:05'},
            {'started': '2025-01-01T10:00:00+00:75', 'finished': finish},
            {'started': 10, 'finished': 15},
        ]
        status = {'startedAt': start, 'finishedAt': finish, 'run': {'kubernetes': {'jobs': jobs}}}
        text = metrics.receipt_metrics([{'status': status}])
        self.assertNotRegex(text, r'(?m)^[ \t]*hybridteam_kubernetes_job_seconds\b')
        values = re.findall(
            r'(?m)^\s*hybridteam_kubernetes_jobs_timed(?:\s*\{\s*\})?[ \t]+(\S+)', text
        )
        self.assertEqual([float(value) for value in values], [0])

    def test_c3_gauge_metadata_and_allowed_labels(self):
        job = {
            'name': 'fixture-job', 'namespace': 'fixture-namespace', 'uid': 'fixture-uid',
            'pod': 'fixture-pod', 'node': 'fixture-node', 'cleaned': True,
            'started': '2025-01-01T10:00:00Z', 'finished': '2025-01-01T10:00:04Z',
        }
        kubernetes = {'cluster': 'fixture-cluster', 'namespace': 'fixture-project', 'jobs': [job]}
        task = {
            'metadata': {'name': 'fixture-task', 'namespace': 'fixture-project'},
            'spec': {'prompt': 'fixture-description'},
            'status': {
                'phase': 'Succeeded', 'plan': {'agent': 'fixture-agent'},
                'run': {'kubernetes': kubernetes},
            },
        }
        text = metrics.receipt_metrics([task])
        families = [
            'hybridteam_kubernetes_jobs',
            'hybridteam_kubernetes_job_seconds',
            'hybridteam_kubernetes_jobs_timed',
        ]
        help_names = re.findall(r'(?m)^\s*#\s*HELP\s+(hybridteam_kubernetes_\w+)[ \t]+\S+', text)
        types = re.findall(r'(?m)^\s*#\s*TYPE\s+(hybridteam_kubernetes_\w+)[ \t]+(\S+)', text)
        self.assertCountEqual(help_names, families)
        self.assertCountEqual(types, [(name, 'gauge') for name in families])
        rows = re.findall(
            r'(?m)^[ \t]*(hybridteam_kubernetes_\w+)(?:[ \t]*\{([^}\n]*)\})?[ \t]+\S+', text
        )
        self.assertCountEqual(
            [(name, re.sub(r'\s+', '', labels).rstrip(',')) for name, labels in rows],
            [
                ('hybridteam_kubernetes_jobs', 'cleanup="confirmed"'),
                ('hybridteam_kubernetes_jobs', 'cleanup="unconfirmed"'),
                ('hybridteam_kubernetes_jobs', 'cleanup="pending"'),
                ('hybridteam_kubernetes_job_seconds', ''),
                ('hybridteam_kubernetes_jobs_timed', ''),
            ],
        )
        self.assertNotRegex(text, r'\{[^}\n]*fixture-')

    def test_c3_untimed_jobs_still_have_count_gauge_metadata(self):
        run = {'kubernetes': {'jobs': [{'cleaned': False}]}}
        text = metrics.receipt_metrics([{'status': {'phase': 'Running', 'run': run}}])
        for name in ('hybridteam_kubernetes_jobs', 'hybridteam_kubernetes_jobs_timed'):
            self.assertRegex(text, rf'(?m)^\s*#\s*HELP\s+{name}[ \t]+\S+')
            self.assertRegex(text, rf'(?m)^\s*#\s*TYPE\s+{name}[ \t]+gauge[ \t]*$')

    def test_c3_empty_project_and_invalid_receipts_emit_no_job_metrics(self):
        kubernetes = {'jobs': [{'cleaned': True}]}
        invalid = [
            None, {}, {'status': []}, {'status': {'run': None}},
            {'status': {'run': [{'kubernetes': kubernetes}]}},
            {'status': {'run': {}, 'kubernetes': kubernetes}},
            {'run': {'kubernetes': kubernetes}},
        ]
        for tasks in ([], invalid):
            text = metrics.receipt_metrics(tasks)
            self.assertNotIn('hybridteam_kubernetes_', text)
            rows = re.findall(
                r'(?m)^\s*hybridteam_run_receipts\s*\{\s*usage\s*=\s*"(\w+)"\s*,?\s*\}[ \t]+(\S+)', text
            )
            self.assertCountEqual(
                [(level, float(value)) for level, value in rows],
                [('complete', 0), ('partial', 0), ('unreported', 0)],
            )

    def test_c3_empty_or_malformed_job_lists_preserve_receipt_coverage(self):
        job = {'cleaned': True, 'started': '2025-01-01T10:00:00Z', 'finished': '2025-01-01T10:00:04Z'}
        sections = [
            None, [], {}, {'jobs': None}, {'jobs': []}, {'jobs': job},
            {'jobs': 'invalid'}, {'jobs': [None]}, {'jobs': [job, 'invalid']},
        ]
        for section in sections:
            text = metrics.receipt_metrics([
                {'status': {'phase': 'Running', 'run': {'kubernetes': section}}},
            ])
            self.assertNotIn('hybridteam_kubernetes_', text)
            values = re.findall(
                r'(?m)^\s*hybridteam_run_receipts\s*\{\s*usage\s*=\s*"unreported"\s*,?\s*\}[ \t]+(\S+)', text
            )
            self.assertEqual([float(value) for value in values], [1])

    def test_c3_existing_project_metrics_without_jobs_are_preserved(self):
        run = {
            'modelProvider': 'demo', 'model': 'small',
            'usage': {'inputTokens': 8, 'outputTokens': 3, 'cachedInputTokens': 2},
            'toolCalls': [{'name': 'build'}],
        }
        status = {
            'observedGeneration': 2, 'evaluation': {'verdict': 'accepted'},
            'startedAt': '2025-01-01T10:00:00Z', 'finishedAt': '2025-01-01T10:00:02.500Z',
            'run': run,
        }
        text = metrics.receipt_metrics([{'metadata': {'generation': 2}, 'status': status}])
        self.assertNotIn('hybridteam_kubernetes_', text)
        expected = [
            ('hybridteam_run_receipts', {'usage': 'complete'}, 1),
            ('hybridteam_run_receipts', {'usage': 'partial'}, 0),
            ('hybridteam_run_receipts', {'usage': 'unreported'}, 0),
            ('hybridteam_recorded_model_tokens', {'provider': 'demo', 'model': 'small', 'direction': 'input'}, 8),
            ('hybridteam_recorded_model_tokens', {'provider': 'demo', 'model': 'small', 'direction': 'output'}, 3),
            ('hybridteam_recorded_cached_input_tokens', {'provider': 'demo', 'model': 'small'}, 2),
            ('hybridteam_observed_tool_calls', {'tool': 'build'}, 1),
            ('hybridteam_recorded_run_duration_seconds', {}, 2.5),
            ('hybridteam_run_duration_receipts', {'duration': 'known'}, 1),
            ('hybridteam_run_duration_receipts', {'duration': 'unknown'}, 0),
            ('hybridteam_delivery_evaluations', {'verdict': 'accepted'}, 1),
            ('hybridteam_delivery_evaluations', {'verdict': 'needs-work'}, 0),
            ('hybridteam_delivery_evaluations', {'verdict': 'unreported'}, 0),
            ('hybridteam_delivery_tokens', {'verdict': 'accepted', 'direction': 'input'}, 8),
            ('hybridteam_delivery_tokens', {'verdict': 'accepted', 'direction': 'output'}, 3),
        ]
        rows = re.findall(r'(?m)^[ \t]*(hybridteam_\w+)(?:[ \t]*\{([^}\n]*)\})?[ \t]+(\S+)', text)
        observed = [
            (name, dict(re.findall(r'(\w+)\s*=\s*"([^"]*)"', labels)), float(value))
            for name, labels, value in rows
        ]
        self.assertCountEqual(observed, expected)
        families = {name for name, labels, value in expected}
        help_names = re.findall(r'(?m)^\s*#\s*HELP\s+(hybridteam_\w+)[ \t]+\S+', text)
        types = re.findall(r'(?m)^\s*#\s*TYPE\s+(hybridteam_\w+)[ \t]+(\S+)', text)
        self.assertCountEqual(help_names, families)
        self.assertCountEqual(types, [(name, 'gauge') for name in families])
