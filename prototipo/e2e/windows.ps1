# Entrada y lectura reales del escritorio para la prueba de extremo a extremo.
param([string]$Action, [int]$X, [int]$Y, [int]$X2, [int]$Y2, [string]$Path, [string]$Text)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
Add-Type @'
using System;
using System.Runtime.InteropServices;
public static class Input {
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
  [DllImport("user32.dll")] public static extern void mouse_event(uint flags, int x, int y, uint data, UIntPtr extra);
  [DllImport("user32.dll")] public static extern void keybd_event(byte key, byte scan, uint flags, UIntPtr extra);
}
'@
[void][Input]::SetProcessDPIAware()

function Key([byte]$code, [bool]$up) { [Input]::keybd_event($code, 0, $(if ($up) { 2 } else { 0 }), [UIntPtr]::Zero) }

switch ($Action) {
  'target' {
    # Ventana roja de posición y tamaño conocidos; queda abierta hasta que la maten.
    $form = New-Object Windows.Forms.Form
    $form.FormBorderStyle = 'None'; $form.StartPosition = 'Manual'; $form.TopMost = $true
    $form.ShowInTaskbar = $false; $form.BackColor = [Drawing.Color]::FromArgb(255, 0, 0)
    if ($Text) {
      # Texto negro sobre blanco para probar el OCR.
      $form.BackColor = [Drawing.Color]::White
      $label = New-Object Windows.Forms.Label
      $label.Dock = 'Fill'; $label.TextAlign = 'MiddleCenter'
      $label.Font = New-Object Drawing.Font('Arial', 28)
      $label.Text = $Text.Replace('|', "`n")
      $form.Controls.Add($label)
    }
    $form.Add_Shown({ $form.SetBounds($X, $Y, $X2, $Y2); [Console]::Out.WriteLine('lista') })
    [Windows.Forms.Application]::Run($form)
  }
  'textbox' {
    # Una caja de texto de otro programa; lo que tenga se va escribiendo en $Path.
    $form = New-Object Windows.Forms.Form
    $form.FormBorderStyle = 'None'; $form.StartPosition = 'Manual'; $form.TopMost = $true
    $box = New-Object Windows.Forms.TextBox
    $box.Dock = 'Fill'; $box.Multiline = $false; $box.Font = New-Object Drawing.Font('Arial', 16)
    $box.Text = $Text
    $box.Add_TextChanged({ [IO.File]::WriteAllText($Path, $box.Text) })
    # Un clic lo selecciona todo; las teclas que lleguen se apuntan para diagnosticar.
    $box.Add_MouseUp({ $box.SelectAll() })
    $box.Add_KeyDown({ [IO.File]::AppendAllText("$Path.teclas", "$($_.KeyData) sel=$($box.SelectionLength); ") })
    $form.Controls.Add($box)
    $form.Add_Shown({ $form.SetBounds($X, $Y, $X2, $Y2); $form.Activate(); $box.Focus(); [Console]::Out.WriteLine('lista') })
    [Windows.Forms.Application]::Run($form)
  }
  'hotkey' {
    # Códigos de tecla separados por comas; sin ellos, Ctrl, Shift, X.
    $codes = @(if ($Text) { $Text.Split(',') } else { 0x11, 0x10, 0x58 })
    foreach ($code in $codes) { Key $code $false }
    [Array]::Reverse($codes)
    foreach ($code in $codes) { Key $code $true }
  }
  'enter' { Key 0x0D $false; Key 0x0D $true }
  'escape' { Key 0x1B $false; Key 0x1B $true }
  'drag' {
    [void][Input]::SetCursorPos($X, $Y); Start-Sleep -Milliseconds 200
    [Input]::mouse_event(2, 0, 0, 0, [UIntPtr]::Zero); Start-Sleep -Milliseconds 200
    foreach ($step in 1..8) {
      [void][Input]::SetCursorPos($X + ($X2 - $X) * $step / 8, $Y + ($Y2 - $Y) * $step / 8)
      [Input]::mouse_event(1, 0, 0, 0, [UIntPtr]::Zero); Start-Sleep -Milliseconds 60
    }
    [void][Input]::SetCursorPos($X2, $Y2); Start-Sleep -Milliseconds 200
    [Input]::mouse_event(4, 0, 0, 0, [UIntPtr]::Zero)
  }
  'wheel' {
    # X2 muescas hacia delante.
    [void][Input]::SetCursorPos($X, $Y); Start-Sleep -Milliseconds 200
    foreach ($step in 1..$X2) {
      [Input]::mouse_event(0x0800, 0, 0, 120, [UIntPtr]::Zero); Start-Sleep -Milliseconds 150
    }
  }
  'clipboard' {
    $image = [Windows.Forms.Clipboard]::GetImage()
    if (-not $image) { '{}'; break }
    $red = 0
    for ($row = 0; $row -lt $image.Height; $row++) {
      for ($column = 0; $column -lt $image.Width; $column++) {
        $pixel = $image.GetPixel($column, $row)
        if ($pixel.R -eq 255 -and $pixel.G -eq 0 -and $pixel.B -eq 0) { $red++ }
      }
    }
    @{ width = $image.Width; height = $image.Height; red = $red } | ConvertTo-Json -Compress
  }
  'rich' {
    # Como al copiar en un programa de verdad: texto, formato y un archivo a la vez.
    $data = New-Object Windows.Forms.DataObject
    $data.SetData([Windows.Forms.DataFormats]::UnicodeText, 'lo de antes')
    $data.SetData([Windows.Forms.DataFormats]::Html, '<b>lo de antes</b>')
    $data.SetData([Windows.Forms.DataFormats]::FileDrop, [string[]]@($Path))
    [Windows.Forms.Clipboard]::SetDataObject($data, $true)
  }
  'richread' {
    $files = [Windows.Forms.Clipboard]::GetFileDropList()
    $html = [Windows.Forms.Clipboard]::GetText([Windows.Forms.TextDataFormat]::Html)
    "$([Windows.Forms.Clipboard]::GetText())|$($html.Contains('<b>lo de antes</b>'))|$($files.Count)"
  }
  'clipboardtext' { [Windows.Forms.Clipboard]::GetText() }
  'clear' { [Windows.Forms.Clipboard]::Clear() }
  'pixel' {
    $dot = New-Object Drawing.Bitmap 1, 1
    [Drawing.Graphics]::FromImage($dot).CopyFromScreen($X, $Y, 0, 0, $dot.Size)
    $color = $dot.GetPixel(0, 0)
    "$($color.R),$($color.G),$($color.B)"
  }
  'screen' {
    $area = [Windows.Forms.SystemInformation]::VirtualScreen
    $shot = New-Object Drawing.Bitmap $area.Width, $area.Height
    [Drawing.Graphics]::FromImage($shot).CopyFromScreen($area.Location, [Drawing.Point]::Empty, $area.Size)
    $shot.Save($Path)
    @{ width = $area.Width; height = $area.Height } | ConvertTo-Json -Compress
  }
}
