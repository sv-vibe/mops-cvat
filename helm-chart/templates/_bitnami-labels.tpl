{{/*
The vendored Bitnami charts share global helper names. PostgreSQL bundles an
older common library whose label helpers only accept the chart context. Helm
can select those helpers when ClickHouse is disabled, but Redis passes a
dictionary with custom labels and the chart context. Accept both call forms
at the parent chart level so disabling a dependency keeps selectors stable.
*/}}
{{- define "common.labels.standard" -}}
{{- $context := . -}}
{{- if hasKey . "context" -}}
  {{- $context = .context -}}
{{- end -}}
{{- $defaults := dict
  "app.kubernetes.io/name" (include "common.names.name" $context)
  "helm.sh/chart" (include "common.names.chart" $context)
  "app.kubernetes.io/instance" $context.Release.Name
  "app.kubernetes.io/managed-by" $context.Release.Service -}}
{{- with $context.Chart.AppVersion -}}
  {{- $_ := set $defaults "app.kubernetes.io/version" . -}}
{{- end -}}
{{- if hasKey . "customLabels" -}}
  {{- include "common.tplvalues.merge" (dict "values" (list .customLabels $defaults) "context" $context) -}}
{{- else -}}
  {{- toYaml $defaults -}}
{{- end -}}
{{- end -}}

{{- define "common.labels.matchLabels" -}}
{{- $context := . -}}
{{- if hasKey . "context" -}}
  {{- $context = .context -}}
{{- end -}}
{{- $defaults := dict
  "app.kubernetes.io/name" (include "common.names.name" $context)
  "app.kubernetes.io/instance" $context.Release.Name -}}
{{- if hasKey . "customLabels" -}}
  {{- $custom := include "common.tplvalues.render" (dict "value" .customLabels "context" $context) | fromYaml -}}
  {{- $defaults = merge (pick $custom "app.kubernetes.io/name" "app.kubernetes.io/instance") $defaults -}}
{{- end -}}
{{- toYaml $defaults -}}
{{- end -}}
