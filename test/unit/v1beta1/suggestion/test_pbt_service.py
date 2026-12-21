# Copyright 2026 The Kubeflow Authors.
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

import grpc
import grpc_testing
import utils

from pkg.apis.manager.v1beta1.python import api_pb2
from pkg.suggestion.v1beta1.pbt.service import PbtService


class TestPbt(unittest.TestCase):
    def setUp(self):
        servicers = {
            api_pb2.DESCRIPTOR.services_by_name["Suggestion"]: PbtService()
        }
        self.test_server = grpc_testing.server_from_dictionary(
            servicers, grpc_testing.strict_real_time()
        )

    def _spec(self, resample_probability=None, parameters=None):
        settings = [
            api_pb2.AlgorithmSetting(name="suggestion_trial_dir", value="/tmp"),
            api_pb2.AlgorithmSetting(name="n_population", value="10"),
            api_pb2.AlgorithmSetting(name="truncation_threshold", value="0.2"),
        ]
        if resample_probability is not None:
            settings.append(
                api_pb2.AlgorithmSetting(
                    name="resample_probability", value=resample_probability
                )
            )
        return api_pb2.ExperimentSpec(
            algorithm=api_pb2.AlgorithmSpec(
                algorithm_name="pbt", algorithm_settings=settings
            ),
            parameter_specs=api_pb2.ExperimentSpec.ParameterSpecs(
                parameters=parameters or []
            ),
        )

    @staticmethod
    def _param(name, parameter_type, min_, max_, step=None):
        feasible_space = api_pb2.FeasibleSpace(min=min_, max=max_)
        if step is not None:
            feasible_space.step = step
        return api_pb2.ParameterSpec(
            name=name, parameter_type=parameter_type, feasible_space=feasible_space
        )

    def test_validate_algorithm_settings(self):
        # Valid, without the optional resample_probability.
        _, _, code, _ = utils.call_validate(self.test_server, self._spec())
        self.assertEqual(code, grpc.StatusCode.OK)

        # Valid, with a resample_probability inside [0, 1]. Its value arrives as a
        # string, so the range check must cast it before comparing.
        _, _, code, _ = utils.call_validate(
            self.test_server, self._spec(resample_probability="0.5")
        )
        self.assertEqual(code, grpc.StatusCode.OK)

        # Invalid, resample_probability outside [0, 1].
        _, _, code, _ = utils.call_validate(
            self.test_server, self._spec(resample_probability="1.5")
        )
        self.assertEqual(code, grpc.StatusCode.INVALID_ARGUMENT)

    def test_validate_parameter_steps(self):
        double = api_pb2.DOUBLE
        integer = api_pb2.INT

        # Valid, a DOUBLE parameter with a positive step.
        _, _, code, _ = utils.call_validate(
            self.test_server,
            self._spec(parameters=[self._param("lr", double, "0.001", "0.1", "0.01")]),
        )
        self.assertEqual(code, grpc.StatusCode.OK)

        # Valid, an INT parameter without a step: it defaults to 1.
        _, _, code, _ = utils.call_validate(
            self.test_server,
            self._spec(parameters=[self._param("layers", integer, "1", "5")]),
        )
        self.assertEqual(code, grpc.StatusCode.OK)

        # Invalid, a DOUBLE parameter without a step. The sampler builds its grid
        # from the step, so it cannot start the experiment without one.
        _, _, code, _ = utils.call_validate(
            self.test_server,
            self._spec(parameters=[self._param("lr", double, "0.001", "0.1")]),
        )
        self.assertEqual(code, grpc.StatusCode.INVALID_ARGUMENT)

        # Invalid, a step of zero for either type: the sampler divides by it.
        for parameter_type in (double, integer):
            _, _, code, _ = utils.call_validate(
                self.test_server,
                self._spec(
                    parameters=[self._param("p", parameter_type, "1", "5", "0")]
                ),
            )
            self.assertEqual(code, grpc.StatusCode.INVALID_ARGUMENT)

        # Invalid, a step that is not a number.
        _, _, code, _ = utils.call_validate(
            self.test_server,
            self._spec(parameters=[self._param("lr", double, "0.001", "0.1", "auto")]),
        )
        self.assertEqual(code, grpc.StatusCode.INVALID_ARGUMENT)


if __name__ == "__main__":
    unittest.main()
