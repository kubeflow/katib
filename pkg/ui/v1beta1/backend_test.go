/*
Copyright 2025 The Kubeflow Authors.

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
	"net/http"
	"net/http/httptest"
	"testing"

	"k8s.io/apimachinery/pkg/api/errors"
	metav1 "k8s.io/apimachinery/pkg/apis/meta/v1"
	"k8s.io/apimachinery/pkg/runtime"
	"k8s.io/apimachinery/pkg/types"
	clientgoscheme "k8s.io/client-go/kubernetes/scheme"
	"sigs.k8s.io/controller-runtime/pkg/client"
	"sigs.k8s.io/controller-runtime/pkg/client/fake"

	experimentsv1beta1 "github.com/kubeflow/katib/pkg/apis/controller/experiments/v1beta1"
	"github.com/kubeflow/katib/pkg/util/v1beta1/katibclient"
)

func newTestUIHandler(t *testing.T, objects ...client.Object) (*KatibUIHandler, client.Client) {
	t.Helper()

	s := runtime.NewScheme()
	if err := clientgoscheme.AddToScheme(s); err != nil {
		t.Fatalf("AddToScheme for client-go failed: %v", err)
	}
	if err := experimentsv1beta1.AddToScheme(s); err != nil {
		t.Fatalf("AddToScheme for Experiments failed: %v", err)
	}

	c := fake.NewClientBuilder().WithScheme(s).WithObjects(objects...).Build()
	return &KatibUIHandler{katibClient: katibclient.NewWithGivenClient(c)}, c
}

// TestStateChangingHandlersRejectOtherMethods verifies that the handlers which change
// cluster state only run for the method the frontend sends, so that a cross site
// request cannot drive them with the browser's Kubeflow session.
func TestStateChangingHandlersRejectOtherMethods(t *testing.T) {
	cases := map[string]struct {
		method  string
		target  string
		handler func(*KatibUIHandler, http.ResponseWriter, *http.Request)
	}{
		"create_experiment with GET": {
			method:  http.MethodGet,
			target:  "/katib/create_experiment/",
			handler: (*KatibUIHandler).CreateExperiment,
		},
		"delete_experiment with GET": {
			method:  http.MethodGet,
			target:  "/katib/delete_experiment/?namespace=kubeflow&experimentName=test-experiment",
			handler: (*KatibUIHandler).DeleteExperiment,
		},
		"add_template with GET": {
			method:  http.MethodGet,
			target:  "/katib/add_template/",
			handler: (*KatibUIHandler).AddTemplate,
		},
		"edit_template with GET": {
			method:  http.MethodGet,
			target:  "/katib/edit_template/",
			handler: (*KatibUIHandler).EditTemplate,
		},
		"delete_template with GET": {
			method:  http.MethodGet,
			target:  "/katib/delete_template/",
			handler: (*KatibUIHandler).DeleteTemplate,
		},
	}

	for name, tc := range cases {
		t.Run(name, func(t *testing.T) {
			handler, _ := newTestUIHandler(t)

			w := httptest.NewRecorder()
			tc.handler(handler, w, httptest.NewRequest(tc.method, tc.target, nil))

			if w.Code != http.StatusMethodNotAllowed {
				t.Errorf("Unexpected status code (-want,+got):\n-%v\n+%v", http.StatusMethodNotAllowed, w.Code)
			}
		})
	}
}

// TestDeleteExperimentRejectsGet verifies that a GET, which a browser sends cross site
// from a link or an image tag, does not delete the Experiment.
func TestDeleteExperimentRejectsGet(t *testing.T) {
	experiment := &experimentsv1beta1.Experiment{
		ObjectMeta: metav1.ObjectMeta{Name: "test-experiment", Namespace: "kubeflow"},
	}
	handler, c := newTestUIHandler(t, experiment)

	r := httptest.NewRequest(http.MethodGet, "/katib/delete_experiment/?namespace=kubeflow&experimentName=test-experiment", nil)
	w := httptest.NewRecorder()
	handler.DeleteExperiment(w, r)

	if w.Code != http.StatusMethodNotAllowed {
		t.Errorf("Unexpected status code (-want,+got):\n-%v\n+%v", http.StatusMethodNotAllowed, w.Code)
	}

	if err := c.Get(r.Context(), types.NamespacedName{Name: "test-experiment", Namespace: "kubeflow"}, &experimentsv1beta1.Experiment{}); err != nil {
		if errors.IsNotFound(err) {
			t.Error("Experiment was deleted by a GET request")
		} else {
			t.Errorf("Get Experiment failed: %v", err)
		}
	}
}
