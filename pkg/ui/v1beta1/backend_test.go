/*
Copyright 2026 The Kubeflow Authors.

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.
*/

package v1beta1

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"

	metav1 "k8s.io/apimachinery/pkg/apis/meta/v1"
	"k8s.io/apimachinery/pkg/runtime"
	"sigs.k8s.io/controller-runtime/pkg/client/fake"

	experimentv1beta1 "github.com/kubeflow/katib/pkg/apis/controller/experiments/v1beta1"
	"github.com/kubeflow/katib/pkg/util/v1beta1/katibclient"
)

func TestFetchExperimentReturnsTypeMeta(t *testing.T) {
	previousDisableAuth := DISABLE_AUTH
	DISABLE_AUTH = "true"
	t.Cleanup(func() { DISABLE_AUTH = previousDisableAuth })

	scheme := runtime.NewScheme()
	if err := experimentv1beta1.AddToScheme(scheme); err != nil {
		t.Fatal(err)
	}
	experiment := &experimentv1beta1.Experiment{
		ObjectMeta: metav1.ObjectMeta{Name: "example", Namespace: "test"},
	}
	kubeClient := fake.NewClientBuilder().WithScheme(scheme).WithObjects(experiment).Build()
	handler := KatibUIHandler{katibClient: katibclient.NewWithGivenClient(kubeClient)}
	req := httptest.NewRequest(http.MethodGet, "/katib/fetch_experiment/?namespace=test&experimentName=example", nil)
	response := httptest.NewRecorder()
	handler.FetchExperiment(response, req)
	if response.Code != http.StatusOK {
		t.Fatalf("FetchExperiment returned HTTP %d: %s", response.Code, response.Body.String())
	}
	var got experimentv1beta1.Experiment
	if err := json.NewDecoder(response.Body).Decode(&got); err != nil {
		t.Fatal(err)
	}
	want := experimentv1beta1.SchemeGroupVersion.WithKind("Experiment")
	if got.GroupVersionKind() != want {
		t.Errorf("experiment group/version/kind = %v, want %v", got.GroupVersionKind(), want)
	}
}
