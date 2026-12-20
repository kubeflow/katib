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

from collections import defaultdict

import optuna

from pkg.apis.manager.v1beta1.python import api_pb2
from pkg.suggestion.v1beta1.internal.constant import (
    CATEGORICAL,
    DISCRETE,
    DOUBLE,
    INTEGER,
    MAX_GOAL,
)
from pkg.suggestion.v1beta1.internal.search_space import HyperParameterSearchSpace
from pkg.suggestion.v1beta1.internal.trial import Assignment


class BaseOptunaService(object):
    def __init__(self, algorithm_name="", algorithm_config=None, search_space=None):
        self.algorithm_name = algorithm_name
        self.algorithm_config = algorithm_config
        self.search_space = search_space
        self.assignments_to_optuna_number = defaultdict(list)
        self.recorded_trial_names = set()
        self.study = None
        self._create_study()

    def _create_study(self):
        sampler = self._create_sampler()
        direction = "maximize" if self.search_space.goal == MAX_GOAL else "minimize"

        self.study = optuna.create_study(sampler=sampler, direction=direction)

    def _create_sampler(self):
        if self.algorithm_name == "tpe" or self.algorithm_name == "multivariate-tpe":
            return optuna.samplers.TPESampler(**self.algorithm_config)

        elif self.algorithm_name == "cmaes":
            return optuna.samplers.CmaEsSampler(**self.algorithm_config)

        elif self.algorithm_name == "random":
            return optuna.samplers.RandomSampler(**self.algorithm_config)

        elif self.algorithm_name == "grid":
            combinations = HyperParameterSearchSpace.convert_to_combinations(
                self.search_space
            )
            return optuna.samplers.GridSampler(combinations, **self.algorithm_config)

    def get_suggestions(self, trials, current_request_number):
        if len(trials) != 0:
            self._tell(trials)
        return self._ask(current_request_number)

    def _ask(self, current_request_number):
        list_of_assignments = []
        for _ in range(current_request_number):
            optuna_trial = self.study.ask(
                fixed_distributions=self._get_optuna_search_space()
            )

            assignments = [Assignment(k, v) for k, v in optuna_trial.params.items()]
            list_of_assignments.append(assignments)

            assignments_key = self._get_assignments_key(assignments)
            self.assignments_to_optuna_number[assignments_key].append(
                optuna_trial.number
            )

        return list_of_assignments

    def _tell(self, trials):
        for trial in trials:
            if trial.name not in self.recorded_trial_names:
                value = float(trial.target_metric.value)
                assignments_key = self._get_assignments_key(trial.assignments)
                optuna_trial_numbers = self.assignments_to_optuna_number[
                    assignments_key
                ]

                if len(optuna_trial_numbers) != 0:
                    # Popped only once tell succeeds: a tell that fails has to
                    # leave the number in place, so the retry passes the same
                    # trial number instead of raising an unknown-trial error.
                    #
                    # skip_if_finished covers the other half of the same case.
                    # Optuna commits the result in a finally block, so a sampler
                    # callback that raises after the commit, which GridSampler
                    # does when it calls Study.stop() on the last grid point,
                    # leaves the trial COMPLETE while the number is still queued
                    # here. The retry has to accept that result rather than fail
                    # on a complete trial.
                    told_trial = self.study.tell(
                        optuna_trial_numbers[0], value, skip_if_finished=True
                    )
                    # Only the result this request carries is reconciled. A trial
                    # that ended in another state, or with another value, is a
                    # real inconsistency and must not be dropped silently.
                    if (
                        told_trial.state != optuna.trial.TrialState.COMPLETE
                        or told_trial.value != value
                    ):
                        raise ValueError(
                            f"Trial {told_trial.number} is already "
                            f"{told_trial.state.name} with value "
                            f"{told_trial.value}, cannot record {value} for it."
                        )
                    optuna_trial_numbers.pop(0)
                    # Recorded only once the trial is in the study: a tell that
                    # fails has to keep raising on the retry, not skip the trial.
                    self.recorded_trial_names.add(trial.name)
                else:
                    raise ValueError(
                        "An unknown trial has been passed in the GetSuggestion request."
                    )

    @staticmethod
    def _get_assignments_key(assignments):
        assignments = sorted(assignments, key=lambda a: a.name)
        assignments_str = [f"{a.name}:{a.value}" for a in assignments]
        return ",".join(assignments_str)

    def _get_optuna_search_space(self):
        search_space = {}

        for param in self.search_space.params:
            if param.type == INTEGER:
                if param.distribution in [api_pb2.UNIFORM, None]:
                    # Uniform integer distribution: samples integers between min and max.
                    # If step is defined, use a quantized version.
                    search_space[param.name] = optuna.distributions.IntDistribution(
                        low=int(param.min),
                        high=int(param.max),
                        log=False,
                        step=int(param.step) if param.step else None,
                    )
                elif param.distribution == api_pb2.LOG_UNIFORM:
                    # Log-uniform integer distribution: used for exponentially varying integers.
                    search_space[param.name] = optuna.distributions.IntDistribution(
                        low=max(1, int(param.min)),
                        high=int(param.max),
                        log=True,
                        step=1,
                    )
                else:
                    raise ValueError(
                        f"Unsupported distribution "
                        f"{api_pb2.Distribution.Name(param.distribution)} for parameter "
                        f"{param.name}. The Optuna suggestion service supports only UNIFORM "
                        f"and LOG_UNIFORM for int parameters."
                    )

            elif param.type == DOUBLE:
                if param.distribution in [api_pb2.UNIFORM, None]:
                    # Uniform float distribution: samples values between min and max.
                    # If step is provided, use a quantized version.
                    search_space[param.name] = optuna.distributions.FloatDistribution(
                        low=float(param.min),
                        high=float(param.max),
                        log=False,
                        step=float(param.step) if param.step else None,
                    )
                elif param.distribution == api_pb2.LOG_UNIFORM:
                    # Log-uniform float distribution: used for exponentially varying values.
                    search_space[param.name] = optuna.distributions.FloatDistribution(
                        low=max(1e-10, float(param.min)),
                        high=float(param.max),
                        log=True,
                        step=None,
                    )
                else:
                    raise ValueError(
                        f"Unsupported distribution "
                        f"{api_pb2.Distribution.Name(param.distribution)} for parameter "
                        f"{param.name}. The Optuna suggestion service supports only UNIFORM "
                        f"and LOG_UNIFORM for double parameters."
                    )

            elif param.type in [CATEGORICAL, DISCRETE]:
                # Categorical & Discrete parameters use a categorical distribution.
                search_space[param.name] = optuna.distributions.CategoricalDistribution(
                    param.list
                )

        return search_space
