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
	"bytes"
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"

	"github.com/google/go-cmp/cmp"
	corev1 "k8s.io/api/core/v1"
	apierrors "k8s.io/apimachinery/pkg/api/errors"
	metav1 "k8s.io/apimachinery/pkg/apis/meta/v1"
	"k8s.io/apimachinery/pkg/runtime"
	"k8s.io/apimachinery/pkg/types"
	"sigs.k8s.io/controller-runtime/pkg/client"
	"sigs.k8s.io/controller-runtime/pkg/client/fake"

	"github.com/kubeflow/katib/pkg/controller.v1beta1/consts"
	"github.com/kubeflow/katib/pkg/util/v1beta1/katibclient"
)

func newTestTemplateHandler(t *testing.T, objects ...client.Object) (*KatibUIHandler, client.Client) {
	t.Helper()

	scm := runtime.NewScheme()
	if err := corev1.AddToScheme(scm); err != nil {
		t.Fatalf("failed to add corev1 scheme: %v", err)
	}

	fakeClient := fake.NewClientBuilder().WithScheme(scm).WithObjects(objects...).Build()
	handler := &KatibUIHandler{
		katibClient: katibclient.NewWithGivenClient(fakeClient),
	}

	prevDisableAuth := DISABLE_AUTH
	DISABLE_AUTH = "true"
	t.Cleanup(func() { DISABLE_AUTH = prevDisableAuth })

	return handler, fakeClient
}

func doTemplateRequest(handlerFn http.HandlerFunc, target, body string) *httptest.ResponseRecorder {
	req := httptest.NewRequest(http.MethodPost, target, bytes.NewBufferString(body))
	rec := httptest.NewRecorder()
	handlerFn(rec, req)
	return rec
}

func TestTemplateHandlersInvalidPayloadsReturnBadRequest(t *testing.T) {
	ns := &corev1.Namespace{ObjectMeta: metav1.ObjectMeta{Name: consts.DefaultKatibNamespace}}
	handler, _ := newTestTemplateHandler(t, ns)

	cases := map[string]struct {
		handler http.HandlerFunc
		target  string
		body    string
	}{
		"AddTemplate rejects null body": {
			handler: handler.AddTemplate,
			target:  "/katib/add_template/",
			body:    "null",
		},
		"AddTemplate rejects invalid JSON": {
			handler: handler.AddTemplate,
			target:  "/katib/add_template/",
			body:    "{not-json",
		},
		"AddTemplate rejects missing updatedConfigMapNamespace": {
			handler: handler.AddTemplate,
			target:  "/katib/add_template/",
			body:    `{"updatedConfigMapName":"cm","updatedConfigMapPath":"a.yaml","updatedTemplateYaml":"kind: Job"}`,
		},
		"AddTemplate rejects non-string updatedConfigMapName": {
			handler: handler.AddTemplate,
			target:  "/katib/add_template/",
			body:    `{"updatedConfigMapNamespace":"kubeflow","updatedConfigMapName":123,"updatedConfigMapPath":"a.yaml","updatedTemplateYaml":"kind: Job"}`,
		},
		"EditTemplate rejects missing configMapPath": {
			handler: handler.EditTemplate,
			target:  "/katib/edit_template/",
			body:    `{"updatedConfigMapNamespace":"kubeflow","updatedConfigMapName":"cm","updatedConfigMapPath":"b.yaml","updatedTemplateYaml":"kind: Job"}`,
		},
		"EditTemplate rejects non-string updatedTemplateYaml": {
			handler: handler.EditTemplate,
			target:  "/katib/edit_template/",
			body:    `{"updatedConfigMapNamespace":"kubeflow","updatedConfigMapName":"cm","configMapPath":"a.yaml","updatedConfigMapPath":"b.yaml","updatedTemplateYaml":true}`,
		},
		"DeleteTemplate rejects missing updatedConfigMapPath": {
			handler: handler.DeleteTemplate,
			target:  "/katib/delete_template/",
			body:    `{"updatedConfigMapNamespace":"kubeflow","updatedConfigMapName":"cm"}`,
		},
		"DeleteTemplate rejects null body": {
			handler: handler.DeleteTemplate,
			target:  "/katib/delete_template/",
			body:    "null",
		},
	}

	for name, tc := range cases {
		t.Run(name, func(t *testing.T) {
			rec := doTemplateRequest(tc.handler, tc.target, tc.body)
			if rec.Code != http.StatusBadRequest {
				t.Errorf("expected status %d, got %d: %s", http.StatusBadRequest, rec.Code, rec.Body.String())
			}
		})
	}
}

func TestUpdateTrialTemplatesOnEmptyExistingConfigMap(t *testing.T) {
	cases := map[string]struct {
		handlerFn func(*KatibUIHandler) http.HandlerFunc
		target    string
		body      string
		wantData  map[string]string
	}{
		"EditTemplate initializes nil ConfigMap data map": {
			handlerFn: func(h *KatibUIHandler) http.HandlerFunc { return h.EditTemplate },
			target:    "/katib/edit_template/",
			body: `{
				"updatedConfigMapNamespace": "kubeflow",
				"updatedConfigMapName": "empty-templates",
				"configMapPath": "old.yaml",
				"updatedConfigMapPath": "new.yaml",
				"updatedTemplateYaml": "apiVersion: batch/v1\nkind: Job"
			}`,
			wantData: map[string]string{
				"new.yaml": "apiVersion: batch/v1\nkind: Job",
			},
		},
		"AddTemplate updates existing ConfigMap with nil Data": {
			handlerFn: func(h *KatibUIHandler) http.HandlerFunc { return h.AddTemplate },
			target:    "/katib/add_template/",
			body: `{
				"updatedConfigMapNamespace": "kubeflow",
				"updatedConfigMapName": "empty-templates",
				"updatedConfigMapPath": "first.yaml",
				"updatedTemplateYaml": "kind: Job"
			}`,
			wantData: map[string]string{
				"first.yaml": "kind: Job",
			},
		},
	}

	for name, tc := range cases {
		t.Run(name, func(t *testing.T) {
			ns := &corev1.Namespace{ObjectMeta: metav1.ObjectMeta{Name: consts.DefaultKatibNamespace}}
			cm := &corev1.ConfigMap{
				ObjectMeta: metav1.ObjectMeta{
					Name:      "empty-templates",
					Namespace: consts.DefaultKatibNamespace,
					Labels:    TrialTemplateLabel,
				},
				Data: nil,
			}
			handler, fakeClient := newTestTemplateHandler(t, ns, cm)

			rec := doTemplateRequest(tc.handlerFn(handler), tc.target, tc.body)
			if rec.Code != http.StatusOK {
				t.Fatalf("expected status 200, got %d: %s", rec.Code, rec.Body.String())
			}

			var updated corev1.ConfigMap
			err := fakeClient.Get(
				context.Background(),
				types.NamespacedName{Name: "empty-templates", Namespace: consts.DefaultKatibNamespace},
				&updated,
			)
			if err != nil {
				t.Fatalf("failed to fetch updated ConfigMap: %v", err)
			}
			if diff := cmp.Diff(tc.wantData, updated.Data); diff != "" {
				t.Errorf("ConfigMap data mismatch (-want +got):\n%s", diff)
			}
		})
	}
}

func TestTemplateLifecycleCreateEditDelete(t *testing.T) {
	ns := &corev1.Namespace{ObjectMeta: metav1.ObjectMeta{Name: consts.DefaultKatibNamespace}}
	handler, fakeClient := newTestTemplateHandler(t, ns)

	// 1. Add first template into a brand-new ConfigMap.
	rec := doTemplateRequest(handler.AddTemplate, "/katib/add_template/", `{
		"updatedConfigMapNamespace": "kubeflow",
		"updatedConfigMapName": "custom-templates",
		"updatedConfigMapPath": "first.yaml",
		"updatedTemplateYaml": "v1"
	}`)
	if rec.Code != http.StatusOK {
		t.Fatalf("AddTemplate create expected 200, got %d: %s", rec.Code, rec.Body.String())
	}

	// 2. Add second template to existing ConfigMap.
	rec = doTemplateRequest(handler.AddTemplate, "/katib/add_template/", `{
		"updatedConfigMapNamespace": "kubeflow",
		"updatedConfigMapName": "custom-templates",
		"updatedConfigMapPath": "second.yaml",
		"updatedTemplateYaml": "v2"
	}`)
	if rec.Code != http.StatusOK {
		t.Fatalf("AddTemplate append expected 200, got %d: %s", rec.Code, rec.Body.String())
	}

	// 3. Rename and update first template.
	rec = doTemplateRequest(handler.EditTemplate, "/katib/edit_template/", `{
		"updatedConfigMapNamespace": "kubeflow",
		"updatedConfigMapName": "custom-templates",
		"configMapPath": "first.yaml",
		"updatedConfigMapPath": "renamed.yaml",
		"updatedTemplateYaml": "v1-edited"
	}`)
	if rec.Code != http.StatusOK {
		t.Fatalf("EditTemplate expected 200, got %d: %s", rec.Code, rec.Body.String())
	}

	// 4. Delete second template; ConfigMap should remain with renamed.yaml.
	rec = doTemplateRequest(handler.DeleteTemplate, "/katib/delete_template/", `{
		"updatedConfigMapNamespace": "kubeflow",
		"updatedConfigMapName": "custom-templates",
		"updatedConfigMapPath": "second.yaml"
	}`)
	if rec.Code != http.StatusOK {
		t.Fatalf("DeleteTemplate partial expected 200, got %d: %s", rec.Code, rec.Body.String())
	}

	var resp TrialTemplatesResponse
	if err := json.Unmarshal(rec.Body.Bytes(), &resp); err != nil {
		t.Fatalf("failed to decode response: %v", err)
	}
	wantResp := TrialTemplatesResponse{
		Data: []TrialTemplatesDataView{
			{
				ConfigMapNamespace: consts.DefaultKatibNamespace,
				ConfigMaps: []ConfigMap{
					{
						ConfigMapName: "custom-templates",
						Templates: []Template{
							{Path: "renamed.yaml", Yaml: "v1-edited"},
						},
					},
				},
			},
		},
	}
	if diff := cmp.Diff(wantResp, resp); diff != "" {
		t.Errorf("response mismatch (-want +got):\n%s", diff)
	}

	// 5. Delete last template; ConfigMap itself should be deleted.
	rec = doTemplateRequest(handler.DeleteTemplate, "/katib/delete_template/", `{
		"updatedConfigMapNamespace": "kubeflow",
		"updatedConfigMapName": "custom-templates",
		"updatedConfigMapPath": "renamed.yaml"
	}`)
	if rec.Code != http.StatusOK {
		t.Fatalf("DeleteTemplate final expected 200, got %d: %s", rec.Code, rec.Body.String())
	}

	var deleted corev1.ConfigMap
	err := fakeClient.Get(
		context.Background(),
		types.NamespacedName{Name: "custom-templates", Namespace: consts.DefaultKatibNamespace},
		&deleted,
	)
	if !apierrors.IsNotFound(err) {
		t.Errorf("expected ConfigMap to be deleted (NotFound), got err=%v", err)
	}
}
