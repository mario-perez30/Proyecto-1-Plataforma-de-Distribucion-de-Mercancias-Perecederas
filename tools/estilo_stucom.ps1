param([string]$Base, [string]$Salida, [string]$LogoStucom, [string]$LogoProyecto)
# Da a la memoria el estilo de la memoria de EasyTeeth (Stucom): portada, índice,
# cabecera con la S de Stucom, títulos subrayados y número de página.
$ErrorActionPreference = 'Stop'
$fuente = 'Aptos'
$w = New-Object -ComObject Word.Application
$w.Visible = $false
try {
    $d = $w.Documents.Open($Base)

    # --- Estilos -----------------------------------------------------------
    $normal = $d.Styles.Item(-1)
    $normal.Font.Name = $fuente; $normal.Font.Size = 12
    $normal.ParagraphFormat.SpaceAfter = 8
    $normal.ParagraphFormat.LineSpacingRule = 5; $normal.ParagraphFormat.LineSpacing = 13.95
    # (id de estilo, tamaño, espacio antes, espacio después)
    foreach ($t in @(@(-2, 20, 0, 12), @(-3, 14, 12, 6), @(-4, 12, 10, 4))) {
        $s = $d.Styles.Item($t[0])
        $s.Font.Name = $fuente; $s.Font.Size = $t[1]; $s.Font.Bold = $true; $s.Font.Italic = $false
        $s.Font.Color = 0
        $s.Font.Underline = $(if ($t[0] -eq -4) { 0 } else { 1 })
        $s.ParagraphFormat.SpaceBefore = $t[2]; $s.ParagraphFormat.SpaceAfter = $t[3]
        $s.ParagraphFormat.KeepWithNext = $true
    }
    $d.Styles.Item(-2).ParagraphFormat.PageBreakBefore = $true     # cada sección en página nueva
    foreach ($n in -20, -21, -22) { $s = $d.Styles.Item($n); $s.Font.Name = $fuente; $s.Font.Size = 12; $s.ParagraphFormat.SpaceAfter = 6 }

    $d.Styles.Item(-4).ParagraphFormat.SpaceBefore = 16      # aire antes de cada subapartado

    # --- Cada apartado (Título 2) en página nueva --------------------------------
    # Salvo el primero de una sección cuando va justo debajo del título de la sección.
    $h1 = $d.Styles.Item(-2).NameLocal; $h2 = $d.Styles.Item(-3).NameLocal
    $previo = ''
    $saltos = 0
    foreach ($p in $d.Paragraphs) {
        $estilo = $p.Style.NameLocal
        if ($estilo -eq $h2 -and $previo -ne $h1) { $p.PageBreakBefore = $true; $saltos++ }
        if ($p.Range.Text.Trim().Length -gt 0 -or $p.Range.InlineShapes.Count -gt 0) { $previo = $estilo }
    }
    "apartados en pagina nueva: $saltos"


    # --- Espacios ----------------------------------------------------------------
    foreach ($tb in $d.Tables) {
        $tb.Range.Font.Size = 10.5; $tb.Range.ParagraphFormat.SpaceAfter = 0; $tb.Range.ParagraphFormat.SpaceBefore = 0
        $tb.TopPadding = 3; $tb.BottomPadding = 3; $tb.LeftPadding = 5; $tb.RightPadding = 5
        $tb.Rows.Item(1).Range.Font.Bold = $true
        $antes = $tb.Range.Paragraphs.Item(1).Previous(1)
        if ($antes -ne $null) { $antes.SpaceAfter = 10 }
        $tras = $tb.Range; $tras.Collapse(0)
        $tras.Paragraphs.Item(1).SpaceBefore = 14
    }
    foreach ($img in $d.InlineShapes) {
        $pp = $img.Range.Paragraphs.Item(1)
        $pp.SpaceBefore = 10; $pp.SpaceAfter = 14; $pp.Alignment = 1
    }
    # Listas: un poco de aire entre elementos y más al terminar la lista
    $enLista = $false; $anterior = $null
    foreach ($p in $d.Paragraphs) {
        $esLista = $p.Range.ListFormat.ListType -gt 0
        if ($esLista) { $p.SpaceAfter = 4 }
        if ($esLista -and -not $enLista -and $anterior -ne $null) { $anterior.SpaceAfter = 8 }
        if (-not $esLista -and $enLista -and $anterior -ne $null) { $anterior.SpaceAfter = 12 }
        $enLista = $esLista; $anterior = $p
    }

    # El primer subpunto de una sección sigue a la explicación de la sección
    # si cabe entero en lo que queda de esa página (para no dejar páginas medio vacías).
    $primeros = @()
    $ultimoTitulo = ''
    foreach ($p in $d.Paragraphs) {
        $estilo = $p.Style.NameLocal
        if ($estilo -eq $h2 -and $ultimoTitulo -eq $h1 -and $p.PageBreakBefore) { $primeros += $p }
        if ($estilo -eq $h1 -or $estilo -eq $h2) { $ultimoTitulo = $estilo }
    }
    $juntados = 0
    foreach ($p in $primeros) {
        # Último párrafo del subpunto: justo antes del siguiente título 1 o 2
        $fin = $p; $sig = $p.Next(1)
        while ($sig -ne $null) {
            $e = $sig.Style.NameLocal
            if ($e -eq $h1 -or $e -eq $h2) { break }
            $fin = $sig; $sig = $sig.Next(1)
        }
        $p.PageBreakBefore = $false
        $d.Repaginate()
        $pagIni = $p.Range.Information(3); $pagFin = $fin.Range.Information(3)
        $pagSeccion = $p.Previous(1).Range.Information(3)
        if ($pagIni -ne $pagFin -or $pagIni -ne $pagSeccion) { $p.PageBreakBefore = $true } else { $juntados++ }
    }
    "subpuntos juntados con su seccion: $juntados de $($primeros.Count)"

    # Apartados cortos que siguen en la misma página que el anterior
    # (al desplegarlos en Word no saltan a otra página).
    $seguidos = @('Objetivo del sistema', 'Condiciones iniciales', 'Condiciones finales')
    $sinSalto = 0
    foreach ($p in $d.Paragraphs) {
        if ($p.Style.NameLocal -eq $h2 -and $seguidos -contains $p.Range.Text.Trim()) {
            $p.PageBreakBefore = $false; $sinSalto++
        }
    }
    "apartados seguidos sin salto: $sinSalto"

    # --- Portada -------------------------------------------------------------
    $d.Range(0, 0).InsertBefore("`rMEMORIA`rPROYECTO 1`rPlataforma de Distribución de Mercancías Perecederas`r`r")
    $ps = $d.Paragraphs
    # (tamaño, negrita, espacio antes)
    $formatos = @(@(12, $false, 40), @(40, $true, 0), @(40, $true, 6), @(18, $false, 24), @(12, $false, 50))
    for ($i = 0; $i -lt $formatos.Count; $i++) {
        $p = $ps.Item($i + 1)
        $p.Style = $d.Styles.Item(-1)
        $p.Range.Font.Size = $formatos[$i][0]; $p.Range.Font.Bold = $formatos[$i][1]
        $p.Alignment = 1; $p.SpaceBefore = $formatos[$i][2]; $p.SpaceAfter = 0
        $p.PageBreakBefore = $false
    }
    $pl = $ps.Item(5)
    $img = $d.InlineShapes.AddPicture($LogoProyecto, $false, $true, $pl.Range)
    $ratio = $img.Height / $img.Width; $img.Width = 380; $img.Height = 380 * $ratio
    $pl.SpaceAfter = 170

    # Datos del curso a la izquierda y el equipo a la derecha, como en EasyTeeth
    $pl.Range.InsertParagraphAfter()
    $pt = $ps.Item(6); $pt.Alignment = 0; $pt.SpaceBefore = 0; $pt.SpaceAfter = 0
    $tabla = $d.Tables.Add($pt.Range, 4, 2)
    $tabla.Borders.Enable = $false
    $izq = @('Fecha: 09/12/2026', 'Stucom 2026 - 2027', 'Proyecto 1 - Memoria técnica del prototipo de IA', 'Máster de FP en Inteligencia Artificial y Big Data')
    $der = @('Mario Pérez', 'Olalla Sánchez Bernad', 'Yixin Huang', '')
    $tabla.Range.Style = $d.Styles.Item(-1)
    $tabla.Range.Font.Size = 11
    $tabla.Range.ParagraphFormat.SpaceAfter = 2; $tabla.Range.ParagraphFormat.SpaceBefore = 0
    $tabla.Range.ParagraphFormat.PageBreakBefore = $false
    for ($f = 1; $f -le 4; $f++) {
        $c = $tabla.Cell($f, 1); $c.Range.Text = $izq[$f - 1]; $c.Range.ParagraphFormat.Alignment = 0
        $c = $tabla.Cell($f, 2); $c.Range.Text = $der[$f - 1]; $c.Range.ParagraphFormat.Alignment = 2
    }
    $tabla.PreferredWidthType = 2; $tabla.PreferredWidth = 100
    $tabla.Columns.Item(1).PreferredWidthType = 2; $tabla.Columns.Item(1).PreferredWidth = 64
    $tabla.Columns.Item(2).PreferredWidthType = 2; $tabla.Columns.Item(2).PreferredWidth = 36

    # --- Índice en página propia ---------------------------------------------
    $intro = $tabla.Range; $intro.Collapse(0)
    $ip = $intro.Paragraphs.Item(1)
    $ip.Range.InsertParagraphBefore(); $ip.Range.InsertParagraphBefore()
    $pIdx = $ip.Previous(2); $pVacio = $ip.Previous(1)
    $pIdx.Range.InsertBefore("Índice:")
    foreach ($q in $pIdx, $pVacio) { $q.Style = $d.Styles.Item(-1) }
    $pIdx.Range.Font.Size = 20; $pIdx.Range.Font.Bold = $true; $pIdx.Range.Font.Underline = 1
    $pIdx.Alignment = 0; $pIdx.SpaceAfter = 12; $pIdx.PageBreakBefore = $true
    $ip.PageBreakBefore = $true
    $rt = $pVacio.Range; $rt.MoveEnd(1, -1) | Out-Null
    $d.TablesOfContents.Add($rt, $true, 1, 3) | Out-Null

    # --- Cabeceras y pies ----------------------------------------------------
    foreach ($sec in $d.Sections) {
        $sec.PageSetup.DifferentFirstPageHeaderFooter = $true
        $sec.PageSetup.TopMargin = 108; $sec.PageSetup.HeaderDistance = 36

        # Portada: solo la S
        $h1 = $sec.Headers.Item(2).Range
        $h1.Text = ''
        $s1 = $d.InlineShapes.AddPicture($LogoStucom, $false, $true, $h1)
        $s1.LockAspectRatio = -1; $s1.ScaleHeight = 100 * 52 / $s1.Height * $s1.ScaleHeight / 100

        # Resto: la S a la izquierda y el curso a la derecha en cursiva gris
        $hr = $sec.Headers.Item(1).Range
        $hr.Text = ''
        $ht = $d.Tables.Add($hr, 1, 2)
        $ht.Borders.Enable = $false
        $ht.PreferredWidthType = 2; $ht.PreferredWidth = 100
        $ht.Columns.Item(1).PreferredWidthType = 2; $ht.Columns.Item(1).PreferredWidth = 20
        $ht.Columns.Item(2).PreferredWidthType = 2; $ht.Columns.Item(2).PreferredWidth = 80
        $s2 = $d.InlineShapes.AddPicture($LogoStucom, $false, $true, $ht.Cell(1, 1).Range)
        $s2.LockAspectRatio = -1; $s2.ScaleHeight = 100 * 52 / $s2.Height * $s2.ScaleHeight / 100
        $c2 = $ht.Cell(1, 2).Range
        $c2.Text = "Máster de FP en Inteligencia Artificial y Big Data`vProyecto 1 - Memoria técnica del prototipo de IA`vSTUCOM 2026 – 2027"
        $c2.Font.Name = $fuente; $c2.Font.Italic = $true; $c2.Font.Size = 10; $c2.Font.Color = 4210752
        $c2.ParagraphFormat.Alignment = 2
        $ht.Cell(1, 2).VerticalAlignment = 1

        # Pie: número de página a la derecha (no en la portada)
        $sec.Footers.Item(1).Range.Text = ''
        $sec.Footers.Item(1).PageNumbers.Add(2, $false) | Out-Null
        $sec.Footers.Item(2).Range.Text = ''
    }

    $d.TablesOfContents.Item(1).Update()
    $d.SaveAs2($Salida, 16)
    "paginas=" + $d.ComputeStatistics(2)
    $d.Close(0)
}
catch { "ERROR: " + $_.Exception.Message; $_.InvocationInfo.PositionMessage }
finally { try { $d.Close(0) } catch {}; $w.Quit() }
