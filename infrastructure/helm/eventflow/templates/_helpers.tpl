{{/*
Common labels shared by all EventFlow Helm resources.
*/}}
{{- define "eventflow.labels" -}}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
app.kubernetes.io/part-of: eventflow
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end -}}

{{/*
Component labels for a named workload.
*/}}
{{- define "eventflow.componentLabels" -}}
app: {{ .name }}
{{ include "eventflow.labels" .context }}
{{- end -}}

{{/*
Fully-qualified Kafka bootstrap address reachable across namespaces (e.g., from KEDA in namespace "keda").
*/}}
{{- define "eventflow.kafkaBootstrap" -}}
{{- printf "kafka.%s.svc.cluster.local:%d" .Release.Namespace (int .Values.kafka.service.port) -}}
{{- end -}}

{{/*
Standard image reference builder.
*/}}
{{- define "eventflow.image" -}}
{{- printf "%s:%s" .repository .tag -}}
{{- end -}}
