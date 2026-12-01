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
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"testing"

	"go.uber.org/mock/gomock"
	authorizationv1 "k8s.io/api/authorization/v1"
	apierrors "k8s.io/apimachinery/pkg/api/errors"
	metav1 "k8s.io/apimachinery/pkg/apis/meta/v1"
	"sigs.k8s.io/controller-runtime/pkg/client"
	"sigs.k8s.io/controller-runtime/pkg/client/fake"
	"sigs.k8s.io/controller-runtime/pkg/client/interceptor"

	experimentv1beta1 "github.com/kubeflow/katib/pkg/apis/controller/experiments/v1beta1"
	"github.com/kubeflow/katib/pkg/controller.v1beta1/consts"
	katibclientmock "github.com/kubeflow/katib/pkg/mock/v1beta1/util/katibclient"
)

// clientAllowingVerb answers SubjectAccessReviews for the given verb only, so a
// request can be authorized to delete an Experiment while not being authorized
// to list the Experiments of its namespace.
func clientAllowingVerb(verb string) client.Client {
	return fake.NewClientBuilder().WithInterceptorFuncs(interceptor.Funcs{
		Create: func(_ context.Context, _ client.WithWatch, obj client.Object, _ ...client.CreateOption) error {
			sar, ok := obj.(*authorizationv1.SubjectAccessReview)
			if !ok {
				return fmt.Errorf("unexpected object: %T", obj)
			}
			sar.Status.Allowed = sar.Spec.ResourceAttributes.Verb == verb
			return nil
		},
	}).Build()
}

func TestDeleteExperimentWithoutListAuthorization(t *testing.T) {
	mockCtrl := gomock.NewController(t)
	defer mockCtrl.Finish()

	disableAuth := DISABLE_AUTH
	DISABLE_AUTH = "false"
	t.Cleanup(func() { DISABLE_AUTH = disableAuth })

	katibClient := katibclientmock.NewMockClient(mockCtrl)
	katibClient.EXPECT().GetClient().Return(clientAllowingVerb(consts.ActionTypeDelete)).AnyTimes()
	k := &KatibUIHandler{katibClient: katibClient}

	experiment := &experimentv1beta1.Experiment{
		ObjectMeta: metav1.ObjectMeta{Name: "exp", Namespace: "team-a"},
	}
	gomock.InOrder(
		katibClient.EXPECT().GetExperiment("exp", "team-a").Return(experiment, nil),
		katibClient.EXPECT().GetExperiment("exp", "team-a").
			Return(nil, apierrors.NewNotFound(experimentv1beta1.Resource("experiments"), "exp")),
	)
	katibClient.EXPECT().DeleteRuntimeObject(experiment).Return(nil)
	// Listing the namespace requires the list verb, which this request doesn't hold.
	katibClient.EXPECT().GetExperimentList(gomock.Any()).Times(0)

	req := httptest.NewRequest(http.MethodDelete, "/katib/delete_experiment/?experimentName=exp&namespace=team-a", nil)
	req.Header.Set(USER_HEADER, "user@team-a")
	rec := httptest.NewRecorder()
	k.DeleteExperiment(rec, req)

	if rec.Code != http.StatusOK {
		t.Fatalf("Unexpected status code: %v, body: %s", rec.Code, rec.Body.String())
	}
	var experiments []ExperimentView
	if err := json.Unmarshal(rec.Body.Bytes(), &experiments); err != nil {
		t.Fatalf("Failed to unmarshal response: %v", err)
	}
	if len(experiments) != 0 {
		t.Errorf("DeleteExperiment returned %d Experiment(s) to a request without list authorization: %v", len(experiments), experiments)
	}
}
