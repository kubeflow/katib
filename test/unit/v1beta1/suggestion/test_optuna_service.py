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

import grpc
import grpc_testing
import optuna
import pytest
import utils

from pkg.apis.manager.v1beta1.python import api_pb2
from pkg.suggestion.v1beta1.internal import constant
from pkg.suggestion.v1beta1.internal.search_space import (
    HyperParameter,
    HyperParameterSearchSpace,
)
from pkg.suggestion.v1beta1.internal.trial import Assignment, Trial
from pkg.suggestion.v1beta1.optuna.base_service import BaseOptunaService
from pkg.suggestion.v1beta1.optuna.service import OptunaService


class TestOptuna:
    def setup_method(self):
        services = {api_pb2.DESCRIPTOR.services_by_name["Suggestion"]: OptunaService()}

        self.test_server = grpc_testing.server_from_dictionary(
            services, grpc_testing.strict_real_time()
        )

    @pytest.mark.parametrize(
        ["algorithm_name", "algorithm_settings"],
        [
            [
                "tpe",
                {
                    "n_startup_trials": "20",
                    "n_ei_candidates": "10",
                    "random_state": "71",
                },
            ],
            [
                "multivariate-tpe",
                {
                    "n_startup_trials": "20",
                    "n_ei_candidates": "10",
                    "random_state": "71",
                },
            ],
            ["cmaes", {"restart_strategy": "ipop", "sigma": "2", "random_state": "71"}],
            ["random", {"random_state": "71"}],
            # ["grid", {"random_state": "71"}],
        ],
    )
    def test_get_suggestion(self, algorithm_name, algorithm_settings):
        experiment = api_pb2.Experiment(
            name="test",
            spec=api_pb2.ExperimentSpec(
                algorithm=api_pb2.AlgorithmSpec(
                    algorithm_name=algorithm_name,
                    algorithm_settings=[
                        api_pb2.AlgorithmSetting(name=name, value=value)
                        for name, value in algorithm_settings.items()
                    ],
                ),
                objective=api_pb2.ObjectiveSpec(type=api_pb2.MAXIMIZE, goal=0.9),
                parameter_specs=api_pb2.ExperimentSpec.ParameterSpecs(
                    parameters=[
                        api_pb2.ParameterSpec(
                            name="param-1",
                            parameter_type=api_pb2.INT,
                            feasible_space=api_pb2.FeasibleSpace(
                                max="5", min="1", list=[]
                            ),
                        ),
                        api_pb2.ParameterSpec(
                            name="param-2",
                            parameter_type=api_pb2.CATEGORICAL,
                            feasible_space=api_pb2.FeasibleSpace(
                                max=None, min=None, list=["cat1", "cat2", "cat3"]
                            ),
                        ),
                        api_pb2.ParameterSpec(
                            name="param-3",
                            parameter_type=api_pb2.DISCRETE,
                            feasible_space=api_pb2.FeasibleSpace(
                                max=None, min=None, list=["3", "2", "6"]
                            ),
                        ),
                        api_pb2.ParameterSpec(
                            name="param-4",
                            parameter_type=api_pb2.DOUBLE,
                            feasible_space=api_pb2.FeasibleSpace(
                                max="5", min="1", step="1", list=[]
                            ),
                        ),
                        api_pb2.ParameterSpec(
                            name="param-5",
                            parameter_type=api_pb2.INT,
                            feasible_space=api_pb2.FeasibleSpace(
                                max="5", min="1", step="2", distribution=api_pb2.UNIFORM
                            ),
                        ),
                        api_pb2.ParameterSpec(
                            name="param-6",
                            parameter_type=api_pb2.INT,
                            feasible_space=api_pb2.FeasibleSpace(
                                max="5", min="1", distribution=api_pb2.UNIFORM
                            ),
                        ),
                        api_pb2.ParameterSpec(
                            name="param-7",
                            parameter_type=api_pb2.INT,
                            feasible_space=api_pb2.FeasibleSpace(
                                max="5",
                                min="1",
                                step="2",
                                distribution=api_pb2.LOG_UNIFORM,
                            ),
                        ),
                        api_pb2.ParameterSpec(
                            name="param-8",
                            parameter_type=api_pb2.INT,
                            feasible_space=api_pb2.FeasibleSpace(
                                max="5", min="1", distribution=api_pb2.LOG_UNIFORM
                            ),
                        ),
                        api_pb2.ParameterSpec(
                            name="param-9",
                            parameter_type=api_pb2.DOUBLE,
                            feasible_space=api_pb2.FeasibleSpace(
                                max="11",
                                min="1",
                                step="2.5",
                                distribution=api_pb2.UNIFORM,
                            ),
                        ),
                        api_pb2.ParameterSpec(
                            name="param-10",
                            parameter_type=api_pb2.DOUBLE,
                            feasible_space=api_pb2.FeasibleSpace(
                                max="11",
                                min="1",
                                step="2.5",
                                distribution=api_pb2.LOG_UNIFORM,
                            ),
                        ),
                        api_pb2.ParameterSpec(
                            name="param-11",
                            parameter_type=api_pb2.DOUBLE,
                            feasible_space=api_pb2.FeasibleSpace(
                                max="5", min="1", distribution=api_pb2.UNIFORM
                            ),
                        ),
                        api_pb2.ParameterSpec(
                            name="param-12",
                            parameter_type=api_pb2.DOUBLE,
                            feasible_space=api_pb2.FeasibleSpace(
                                max="5", min="1", distribution=api_pb2.LOG_UNIFORM
                            ),
                        ),
                    ]
                ),
            ),
        )

        # Run the first suggestion with no previous trials in the request
        request = api_pb2.GetSuggestionsRequest(
            experiment=experiment,
            trials=[],
            current_request_number=2,
        )

        get_suggestion = self.test_server.invoke_unary_unary(
            method_descriptor=(
                api_pb2.DESCRIPTOR.services_by_name["Suggestion"].methods_by_name[
                    "GetSuggestions"
                ]
            ),
            invocation_metadata={},
            request=request,
            timeout=1,
        )

        response, metadata, code, details = get_suggestion.termination()
        assert code == grpc.StatusCode.OK
        assert 2 == len(response.parameter_assignments)

        # Run the second suggestion with trials whose parameters are assigned in the first request
        trials = [
            api_pb2.Trial(
                name="test-asfjh",
                spec=api_pb2.TrialSpec(
                    objective=api_pb2.ObjectiveSpec(
                        type=api_pb2.MAXIMIZE,
                        objective_metric_name="metric-2",
                        goal=0.9,
                    ),
                    parameter_assignments=api_pb2.TrialSpec.ParameterAssignments(
                        assignments=response.parameter_assignments[0].assignments
                    ),
                ),
                status=api_pb2.TrialStatus(
                    condition=api_pb2.TrialStatus.TrialConditionType.SUCCEEDED,
                    observation=api_pb2.Observation(
                        metrics=[
                            api_pb2.Metric(name="metric-1", value="435"),
                            api_pb2.Metric(name="metric-2", value="5643"),
                        ]
                    ),
                ),
            ),
            api_pb2.Trial(
                name="test-234hs",
                spec=api_pb2.TrialSpec(
                    objective=api_pb2.ObjectiveSpec(
                        type=api_pb2.MAXIMIZE,
                        objective_metric_name="metric-2",
                        goal=0.9,
                    ),
                    parameter_assignments=api_pb2.TrialSpec.ParameterAssignments(
                        assignments=response.parameter_assignments[1].assignments
                    ),
                ),
                status=api_pb2.TrialStatus(
                    condition=api_pb2.TrialStatus.TrialConditionType.SUCCEEDED,
                    observation=api_pb2.Observation(
                        metrics=[
                            api_pb2.Metric(name="metric-1", value="123"),
                            api_pb2.Metric(name="metric-2", value="3028"),
                        ]
                    ),
                ),
            ),
        ]

        request = api_pb2.GetSuggestionsRequest(
            experiment=experiment,
            trials=trials,
            current_request_number=2,
        )

        get_suggestion = self.test_server.invoke_unary_unary(
            method_descriptor=(
                api_pb2.DESCRIPTOR.services_by_name["Suggestion"].methods_by_name[
                    "GetSuggestions"
                ]
            ),
            invocation_metadata={},
            request=request,
            timeout=1,
        )

        response, metadata, code, details = get_suggestion.termination()
        assert code == grpc.StatusCode.OK
        assert 2 == len(response.parameter_assignments)

    @pytest.mark.parametrize(
        [
            "algorithm_name",
            "algorithm_settings",
            "max_trial_count",
            "parameters",
            "result",
        ],
        [
            # Invalid algorithm name
            ["invalid", {}, 1, [], grpc.StatusCode.INVALID_ARGUMENT],
            # [TPE] Valid case
            [
                "tpe",
                {"n_startup_trials": "5", "n_ei_candidates": "24", "random_state": "1"},
                100,
                [],
                grpc.StatusCode.OK,
            ],
            # [TPE] Invalid parameter name
            ["tpe", {"invalid": "5"}, 100, [], grpc.StatusCode.INVALID_ARGUMENT],
            # [TPE] Invalid n_startup_trials
            [
                "tpe",
                {"n_startup_trials": "-1"},
                100,
                [],
                grpc.StatusCode.INVALID_ARGUMENT,
            ],
            # [TPE] Invalid n_ei_candidate
            [
                "tpe",
                {"n_ei_candidate": "-1"},
                100,
                [],
                grpc.StatusCode.INVALID_ARGUMENT,
            ],
            # [TPE] Invalid random_state
            ["tpe", {"random_state": "-1"}, 100, [], grpc.StatusCode.INVALID_ARGUMENT],
            # [Multivariate-TPE] Valid case
            [
                "multivariate-tpe",
                {"n_startup_trials": "5", "n_ei_candidates": "24", "random_state": "1"},
                100,
                [],
                grpc.StatusCode.OK,
            ],
            # [CMAES] Valid case
            [
                "cmaes",
                {"restart_strategy": "ipop", "sigma": "0.1", "random_state": "10"},
                20,
                [
                    {
                        "name": "param-1",
                        "type": api_pb2.INT,
                        "feasible_space": api_pb2.FeasibleSpace(
                            max="5", min="1", list=[]
                        ),
                    },
                    {
                        "name": "param-2",
                        "type": api_pb2.INT,
                        "feasible_space": api_pb2.FeasibleSpace(
                            max="10", min="9", list=[]
                        ),
                    },
                ],
                grpc.StatusCode.OK,
            ],
            # [CMAES] Invalid parameter name
            [
                "cmaes",
                {"invalid": "invalid", "sigma": "0.1"},
                100,
                [
                    {
                        "name": "param-1",
                        "type": api_pb2.INT,
                        "feasible_space": api_pb2.FeasibleSpace(
                            max="5", min="1", list=[]
                        ),
                    },
                    {
                        "name": "param-2",
                        "type": api_pb2.INT,
                        "feasible_space": api_pb2.FeasibleSpace(
                            max="10", min="9", list=[]
                        ),
                    },
                ],
                grpc.StatusCode.INVALID_ARGUMENT,
            ],
            # [CMAES] Invalid restart_strategy
            [
                "cmaes",
                {"restart_strategy": "invalid", "sigma": "0.1"},
                15,
                [
                    {
                        "name": "param-1",
                        "type": api_pb2.INT,
                        "feasible_space": api_pb2.FeasibleSpace(
                            max="5", min="1", list=[]
                        ),
                    },
                    {
                        "name": "param-2",
                        "type": api_pb2.INT,
                        "feasible_space": api_pb2.FeasibleSpace(
                            max="10", min="9", list=[]
                        ),
                    },
                ],
                grpc.StatusCode.INVALID_ARGUMENT,
            ],
            # [CMAES] Invalid sigma
            [
                "cmaes",
                {"restart_strategy": "None", "sigma": "-10"},
                55,
                [
                    {
                        "name": "param-1",
                        "type": api_pb2.INT,
                        "feasible_space": api_pb2.FeasibleSpace(
                            max="5", min="1", list=[]
                        ),
                    },
                    {
                        "name": "param-2",
                        "type": api_pb2.INT,
                        "feasible_space": api_pb2.FeasibleSpace(
                            max="10", min="9", list=[]
                        ),
                    },
                ],
                grpc.StatusCode.INVALID_ARGUMENT,
            ],
            # [CMAES] Invalid random_state
            [
                "cmaes",
                {"sigma": "0.2", "random_state": "-20"},
                25,
                [
                    {
                        "name": "param-1",
                        "type": api_pb2.INT,
                        "feasible_space": api_pb2.FeasibleSpace(
                            max="5", min="1", list=[]
                        ),
                    },
                    {
                        "name": "param-2",
                        "type": api_pb2.INT,
                        "feasible_space": api_pb2.FeasibleSpace(
                            max="10", min="9", list=[]
                        ),
                    },
                ],
                grpc.StatusCode.INVALID_ARGUMENT,
            ],
            # [CMAES] Invalid number of parameters
            [
                "cmaes",
                {"sigma": "0.2"},
                5,
                [
                    {
                        "name": "param-1",
                        "type": api_pb2.INT,
                        "feasible_space": api_pb2.FeasibleSpace(
                            max="5", min="1", list=[]
                        ),
                    }
                ],
                grpc.StatusCode.INVALID_ARGUMENT,
            ],
            # [RANDOM] Valid Case
            [
                "random",
                {"random_state": "10"},
                23,
                [
                    {
                        "name": "param-1",
                        "type": api_pb2.INT,
                        "feasible_space": api_pb2.FeasibleSpace(
                            max="5", min="1", list=[]
                        ),
                    },
                    {
                        "name": "param-2",
                        "type": api_pb2.INT,
                        "feasible_space": api_pb2.FeasibleSpace(
                            max="10", min="9", list=[]
                        ),
                    },
                ],
                grpc.StatusCode.OK,
            ],
            # [RANDOM] Invalid parameter name
            [
                "random",
                {"invalid": "invalid"},
                33,
                [],
                grpc.StatusCode.INVALID_ARGUMENT,
            ],
            # [RANDOM] Invalid random_state
            [
                "random",
                {"random_state": "-1"},
                33,
                [],
                grpc.StatusCode.INVALID_ARGUMENT,
            ],
            # [GRID] Valid Case
            [
                "grid",
                {"random_state": "10"},
                5,
                [
                    {
                        "name": "param-1",
                        "type": api_pb2.INT,
                        "feasible_space": api_pb2.FeasibleSpace(
                            max="5", min="1", list=[]
                        ),
                    },
                ],
                grpc.StatusCode.OK,
            ],
            # [GRID] Invalid parameter name
            ["grid", {"invalid": "invalid"}, 33, [], grpc.StatusCode.INVALID_ARGUMENT],
            # [GRID] Invalid random_state
            ["grid", {"random_state": "-1"}, 10, [], grpc.StatusCode.INVALID_ARGUMENT],
            # [GRID] Invalid feasible_space
            [
                "grid",
                {"random_state": "1"},
                26,
                [
                    {
                        "name": "param-1",
                        "type": api_pb2.DOUBLE,
                        "feasible_space": api_pb2.FeasibleSpace(
                            max="5", min="1", list=[]
                        ),
                    },
                ],
                grpc.StatusCode.INVALID_ARGUMENT,
            ],
            # [GRID] Invalid max_trial_count
            [
                "grid",
                {"random_state": "1"},
                26,
                [
                    {
                        "name": "param-1",
                        "type": api_pb2.INT,
                        "feasible_space": api_pb2.FeasibleSpace(
                            max="5", min="1", list=[]
                        ),
                    },
                    {
                        "name": "param-2",
                        "type": api_pb2.DOUBLE,
                        "feasible_space": api_pb2.FeasibleSpace(
                            max="5", min="1", step="1", list=[]
                        ),
                    },
                ],
                grpc.StatusCode.INVALID_ARGUMENT,
            ],
        ],
    )
    def test_validate_algorithm_settings(
        self, algorithm_name, algorithm_settings, max_trial_count, parameters, result
    ):
        experiment_spec = api_pb2.ExperimentSpec(
            max_trial_count=max_trial_count,
            algorithm=api_pb2.AlgorithmSpec(
                algorithm_name=algorithm_name,
                algorithm_settings=[
                    api_pb2.AlgorithmSetting(name=name, value=value)
                    for name, value in algorithm_settings.items()
                ],
            ),
            parameter_specs=api_pb2.ExperimentSpec.ParameterSpecs(
                parameters=[
                    api_pb2.ParameterSpec(
                        name=param["name"],
                        parameter_type=param["type"],
                        feasible_space=param["feasible_space"],
                    )
                    for param in parameters
                ]
            ),
        )
        _, _, code, _ = utils.call_validate(self.test_server, experiment_spec)
        assert code == result


class TestOptunaUnsupportedDistribution:
    @pytest.mark.parametrize(
        ["param_type", "distribution"],
        [
            ["double", api_pb2.NORMAL],
            ["double", api_pb2.LOG_NORMAL],
            ["int", api_pb2.NORMAL],
            ["int", api_pb2.LOG_NORMAL],
        ],
    )
    def test_unsupported_distribution_raises(self, param_type, distribution):
        # The Optuna suggestion service only maps UNIFORM and LOG_UNIFORM. A param
        # with NORMAL or LOG_NORMAL used to be dropped from the search space without
        # any error, so the hyperparameter was silently never tuned (#2665). It must
        # now fail loudly instead.
        search_space = HyperParameterSearchSpace()
        search_space.goal = constant.MAX_GOAL
        if param_type == "double":
            param = HyperParameter.double("x", "0.1", "0.9", "", distribution)
        else:
            param = HyperParameter.int("x", "1", "9", "1", distribution)
        search_space.params = [param]

        service = BaseOptunaService(
            algorithm_name="random",
            algorithm_config={},
            search_space=search_space,
        )

        with pytest.raises(ValueError, match="Unsupported distribution"):
            service.get_suggestions([], 1)


if __name__ == "__main__":
    pytest.main()


class TestOptunaTellRetry:
    """A tell that fails must not mark the trial recorded, so the retry raises again."""

    def _service(self):
        experiment = api_pb2.Experiment(
            name="test",
            spec=api_pb2.ExperimentSpec(
                algorithm=api_pb2.AlgorithmSpec(
                    algorithm_name="grid",
                    algorithm_settings=[
                        api_pb2.AlgorithmSetting(name="random_state", value="71")
                    ],
                ),
                objective=api_pb2.ObjectiveSpec(type=api_pb2.MAXIMIZE, goal=0.9),
                parameter_specs=api_pb2.ExperimentSpec.ParameterSpecs(
                    parameters=[
                        api_pb2.ParameterSpec(
                            name="width",
                            parameter_type=api_pb2.INT,
                            feasible_space=api_pb2.FeasibleSpace(
                                max="4", min="1", step="1", list=[]
                            ),
                        ),
                    ]
                ),
            ),
        )
        return BaseOptunaService(
            algorithm_name="grid",
            algorithm_config={},
            search_space=HyperParameterSearchSpace.convert(experiment),
        )

    def test_unknown_trial_raises_on_every_attempt(self):
        # A fresh instance has no assignment bookkeeping, which is the state a
        # restarted service is in when it receives the retried request.
        service = self._service()
        trial = Trial(
            name="trial-1",
            assignments=[Assignment(name="width", value="4")],
            target_metric=api_pb2.Metric(name="accuracy", value="0.75"),
            metric_name="accuracy",
            additional_metrics=[],
            labels=[],
        )

        with pytest.raises(ValueError):
            service._tell([trial])

        # Before the fix the name was recorded by the failed attempt, so this
        # second call skipped the trial and returned quietly.
        with pytest.raises(ValueError):
            service._tell([trial])


class TestOptunaTellOrdering:
    """A tell that fails must leave the trial number queued for the retry."""

    def _service_with_pending_trial(self):
        experiment = api_pb2.Experiment(
            name="test",
            spec=api_pb2.ExperimentSpec(
                algorithm=api_pb2.AlgorithmSpec(
                    algorithm_name="grid",
                    algorithm_settings=[
                        api_pb2.AlgorithmSetting(name="random_state", value="71")
                    ],
                ),
                objective=api_pb2.ObjectiveSpec(type=api_pb2.MAXIMIZE, goal=0.9),
                parameter_specs=api_pb2.ExperimentSpec.ParameterSpecs(
                    parameters=[
                        api_pb2.ParameterSpec(
                            name="width",
                            parameter_type=api_pb2.INT,
                            feasible_space=api_pb2.FeasibleSpace(
                                max="4", min="1", step="1", list=[]
                            ),
                        ),
                    ]
                ),
            ),
        )
        service = BaseOptunaService(
            algorithm_name="grid",
            algorithm_config={},
            search_space=HyperParameterSearchSpace.convert(experiment),
        )
        assignments = service._ask(1)[0]
        key = service._get_assignments_key(assignments)
        number = service.assignments_to_optuna_number[key][0]
        trial = Trial(
            name="trial-1",
            assignments=assignments,
            target_metric=api_pb2.Metric(name="accuracy", value="0.75"),
            metric_name="accuracy",
            additional_metrics=[],
            labels=[],
        )
        return service, key, number, trial

    def test_failed_tell_keeps_the_number_for_the_retry(self, monkeypatch):
        service, key, number, trial = self._service_with_pending_trial()
        passed_numbers = []
        real_tell = service.study.tell

        def flaky_tell(*args, **kwargs):
            passed_numbers.append(args[0])
            if len(passed_numbers) == 1:
                raise RuntimeError("simulated write failure before the tell lands")
            return real_tell(*args, **kwargs)

        monkeypatch.setattr(service.study, "tell", flaky_tell)

        with pytest.raises(RuntimeError):
            service._tell([trial])

        # The failed attempt must leave the number queued, so the retry replays it
        # instead of running out and raising an unknown-trial error.
        assert service.assignments_to_optuna_number[key] == [number]

        service._tell([trial])

        assert passed_numbers == [number, number]
        assert service.assignments_to_optuna_number[key] == []
        assert "trial-1" in service.recorded_trial_names


class TestOptunaCommittedTellRetry:
    """A tell that fails after Optuna committed the result must reconcile on retry."""

    def _service_with_four_points(self):
        experiment = api_pb2.Experiment(
            name="test",
            spec=api_pb2.ExperimentSpec(
                algorithm=api_pb2.AlgorithmSpec(
                    algorithm_name="grid",
                    algorithm_settings=[
                        api_pb2.AlgorithmSetting(name="random_state", value="71")
                    ],
                ),
                objective=api_pb2.ObjectiveSpec(type=api_pb2.MAXIMIZE, goal=0.9),
                parameter_specs=api_pb2.ExperimentSpec.ParameterSpecs(
                    parameters=[
                        api_pb2.ParameterSpec(
                            name="width",
                            parameter_type=api_pb2.INT,
                            feasible_space=api_pb2.FeasibleSpace(
                                max="4", min="1", step="1", list=[]
                            ),
                        ),
                    ]
                ),
            ),
        )
        return BaseOptunaService(
            algorithm_name="grid",
            algorithm_config={},
            search_space=HyperParameterSearchSpace.convert(experiment),
        )

    def _trials(self, points):
        return [
            Trial(
                name=f"trial-{i}",
                assignments=point,
                target_metric=api_pb2.Metric(name="accuracy", value=str(0.5 + i / 10)),
                metric_name="accuracy",
                additional_metrics=[],
                labels=[],
            )
            for i, point in enumerate(points)
        ]

    def test_retry_accepts_a_result_committed_before_the_failure(self):
        # On the last point of a full grid, GridSampler.after_trial calls
        # Study.stop() outside optimize and raises. Optuna commits the result in
        # a finally block first, so the trial is COMPLETE while the number is
        # still queued here. The retry has to accept that committed result
        # instead of raising "Cannot tell a COMPLETE trial" forever.
        service = self._service_with_four_points()
        points = service.get_suggestions([], 4)
        trials = self._trials(points)
        key = service._get_assignments_key(points[3])

        with pytest.raises(RuntimeError, match="Study.stop"):
            service.get_suggestions(trials, 1)

        assert [t.state for t in service.study.trials] == [
            optuna.trial.TrialState.COMPLETE
        ] * 4
        number = service.assignments_to_optuna_number[key][0]
        assert service.study.trials[number].value == 0.8
        assert service.assignments_to_optuna_number[key] == [number]
        assert "trial-3" not in service.recorded_trial_names

        suggestions = service.get_suggestions(trials, 1)

        assert len(suggestions) == 1
        assert "trial-3" in service.recorded_trial_names
        assert service.assignments_to_optuna_number[key] == []

    def test_retry_rejects_a_committed_result_with_another_value(self):
        # Reconciliation must not swallow a real inconsistency: a finished trial
        # that holds a different result is not the result this request carries.
        service = self._service_with_four_points()
        points = service.get_suggestions([], 1)
        trial = self._trials(points)[0]
        key = service._get_assignments_key(points[0])
        number = service.assignments_to_optuna_number[key][0]
        service.study.tell(number, 0.4)

        with pytest.raises(ValueError, match="cannot record 0.5 for it"):
            service._tell([trial])

        assert service.assignments_to_optuna_number[key] == [number]
        assert trial.name not in service.recorded_trial_names

    def test_retry_rejects_a_finished_trial_that_is_not_complete(self):
        service = self._service_with_four_points()
        points = service.get_suggestions([], 1)
        trial = self._trials(points)[0]
        key = service._get_assignments_key(points[0])
        number = service.assignments_to_optuna_number[key][0]
        service.study.tell(number, state=optuna.trial.TrialState.PRUNED)

        with pytest.raises(ValueError, match="cannot record 0.5 for it"):
            service._tell([trial])

        assert service.assignments_to_optuna_number[key] == [number]
        assert trial.name not in service.recorded_trial_names
