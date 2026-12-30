# Copyright 2022 The Kubeflow Authors.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#    http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import unittest
from unittest.mock import patch

from pkg.apis.manager.v1beta1.python import api_pb2
from pkg.suggestion.v1beta1.hyperband.service import HyperBandParam, HyperbandService


class TestHyperbandDiscrete(unittest.TestCase):
    def test_discrete_trial_preserves_feasible_values(self):
        experiment = api_pb2.Experiment()
        parameters = experiment.spec.parameter_specs.parameters
        for name, values in [
            ("learning_rate", ["1e-3", "0.25"]),
            ("batch_size", ["16", "32"]),
        ]:
            param = parameters.add(name=name, parameter_type=api_pb2.DISCRETE)
            param.feasible_space.list.extend(values)

        with patch(
            "pkg.suggestion.v1beta1.hyperband.parameter.ParameterConfig.random_sample",
            side_effect=[[0.002, 30], [0.24, 17]],
        ):
            trials = HyperbandService()._make_master_bracket(
                experiment, HyperBandParam(n=2, r=1)
            )

        self.assertEqual(
            [[a.value for a in t.parameter_assignments.assignments] for t in trials],
            [["1e-3", "32"], ["0.25", "16"]],
        )
