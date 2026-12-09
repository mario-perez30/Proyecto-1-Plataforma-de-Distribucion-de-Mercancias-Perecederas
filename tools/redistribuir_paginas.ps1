param([string]$Docx, [double]$Minimo = 0.5)
# Redistribuye las páginas de la memoria en Word sin cambiar su texto:
#  - si la página anterior a un título con salto de página queda llena menos
#    de $Minimo (0,5 = la mitad), quita ese salto para que el título siga en ella;
#  - quita los párrafos vacíos del final que crean una página en blanco.
# Uso: powershell -File tools\redistribuir_paginas.ps1 -Docx "docs\...docx"
$ErrorActionPreference = 'Stop'
$w = New-Object -ComObject Word.Application
$w.Visible = $false
try {
    $d = $w.Documents.Open((Resolve-Path $Docx).Path)
    $ps = $d.Sections.Item(1).PageSetup
    $arriba = $ps.TopMargin; $util = $ps.PageHeight - $ps.TopMargin - $ps.BottomMargin

    # Títulos de nivel 1 y 2 que empiezan en página nueva (por el estilo o a mano)
    $titulos = @()
    foreach ($p in $d.Paragraphs) {
        if ($p.OutlineLevel -le 2 -and $p.Format.PageBreakBefore -and $p.Range.Text.Trim().Length -gt 0) { $titulos += $p }
    }
    $quitados = 0
    foreach ($p in $titulos) {
        $d.Repaginate()
        $fin = $d.Range($p.Range.Start - 1, $p.Range.Start - 1)
        $y = $fin.Information(6)            # posición vertical del final de lo anterior
        $lleno = ($y + 20 - $arriba) / $util
        if ($lleno -lt $Minimo) { $p.Format.PageBreakBefore = $false; $quitados++ }
    }
    "saltos quitados: $quitados de $($titulos.Count)"

    # Párrafos vacíos al final del documento
    $vacios = 0
    while ($d.Paragraphs.Count -gt 1) {
        $u = $d.Paragraphs.Last
        if ($u.Range.Text.Trim().Length -gt 0 -or $u.Range.Tables.Count -gt 0 -or $u.Range.InlineShapes.Count -gt 0) { break }
        $prev = $u.Previous(1)
        if ($prev -eq $null -or $prev.Range.Tables.Count -gt 0) {
            # Tras una tabla Word exige un párrafo: se deja mínimo para que no salte de página
            $u.Range.Font.Size = 1; $u.SpaceBefore = 0; $u.SpaceAfter = 0
            $u.LineSpacingRule = 4; $u.LineSpacing = 1; $u.PageBreakBefore = $false
            break
        }
        $u.Range.Delete() | Out-Null; $vacios++
        if ($vacios -gt 20) { break }
    }
    "parrafos vacios quitados al final: $vacios"

    $d.TablesOfContents | ForEach-Object { $_.Update() }
    $d.Save()
    "paginas=" + $d.ComputeStatistics(2)
    $d.Close(0)
}
catch { "ERROR: " + $_.Exception.Message; $_.InvocationInfo.PositionMessage }
finally { $w.Quit() }
