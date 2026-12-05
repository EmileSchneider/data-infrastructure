$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true

Set-Location $PSScriptRoot
uv sync --frozen

$series = @(
    @('US_T10Y2Y',    'T10Y2Y',       'Rates',     'Leading',    'Level'),
    @('US_T10Y3M',    'T10Y3M',       'Rates',     'Leading',    'Level'),
    @('US_REAL_10Y',  'DFII10',       'Rates',     'Leading',    'Level'),
    @('US_IG_OAS',    'BAMLC0A0CM',   'Credit',    'Leading',    'Level'),
    @('US_HY_OAS',    'BAMLH0A0HYM2', 'Credit',    'Leading',    'Level'),
    @('US_USD_BROAD', 'DTWEXBGS',     'FX',        'Leading',    'Level'),
    @('US_M2',        'M2SL',         'Liquidity', 'Leading',    'YoY_Pct'),
    @('US_UMCSENT',   'UMCSENT',      'Survey',    'Leading',    'Level'),
    @('US_PERMITS',   'PERMIT',       'Survey',    'Leading',    'YoY_Pct'),
    @('US_ICSA',      'ICSA',         'Labor',     'Coincident', 'Level'),
    @('US_CCSA',      'CCSA',         'Labor',     'Coincident', 'Level'),
    @('US_NFP',       'PAYEMS',       'Labor',     'Coincident', 'MoM_Diff'),
    @('US_UNRATE',    'UNRATE',       'Labor',     'Coincident', 'Level'),
    @('US_CPI',       'CPIAUCSL',     'Inflation', 'Coincident', 'YoY_Pct'),
    @('US_PPI',       'PPIACO',       'Inflation', 'Coincident', 'YoY_Pct'),
    @('US_INDPRO',    'INDPRO',       'Activity',  'Coincident', 'YoY_Pct'),
    @('US_DGORDER',   'DGORDER',      'Activity',  'Coincident', 'YoY_Pct'),
    @('US_REAL_GDP',  'GDPC1',        'GDP',       'Lagging',    'QoQ_Pct')
)

foreach ($s in $series) {
    uv run DataGatherer/DataGatherer.py macro add $s[0] $s[1] -c $s[2] -l $s[3] -t $s[4]
}