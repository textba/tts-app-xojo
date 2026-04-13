' VideoRenderer.xojo_code
' Xojo Module — Video Frame Rendering and Assembly
' Demonstrates Xojo's BASIC-like syntax with image/video operations

Class VideoRenderer
  ' Properties
  Dim OutputWidth As Integer
  Dim OutputHeight As Integer
  Dim BackgroundColor As Color
  Dim HighlightColor As Color
  Dim NormalTextColor As Color
  Dim FontSize As Integer

  ' Constructor
  Sub Constructor(width As Integer, height As Integer)
    Self.OutputWidth = width
    Self.OutputHeight = height
    Self.BackgroundColor = RGB(15, 23, 42)
    Self.HighlightColor = RGB(253, 224, 71)
    Self.NormalTextColor = RGB(100, 116, 139)
    Self.FontSize = CType(width * 0.035, Integer)
  End Sub

  ' Render highlighted sentence frames for text-mode video
  Function RenderHighlightedFrames(text As String, audioDuration As Double, outputDir As String, baseName As String) As FrameInfo()
    Dim frames() As FrameInfo
    Dim sentences() As String = SplitSentences(text)

    If UBound(sentences) < 0 Then
      sentences.Append(text)
    End If

    ' Calculate proportional duration per sentence
    Dim totalChars As Integer = 0
    Dim i As Integer
    For i = 0 To UBound(sentences)
      totalChars = totalChars + Len(sentences(i))
    Next
    If totalChars = 0 Then totalChars = 1

    Dim durations() As Double
    For i = 0 To UBound(sentences)
      Dim rawDur As Double = (Len(sentences(i)) / totalChars) * audioDuration
      durations.Append(Max(rawDur, 2.0))
    Next

    ' Rescale to match total audio duration
    Dim durTotal As Double = 0
    For i = 0 To UBound(durations)
      durTotal = durTotal + durations(i)
    Next
    If durTotal > 0 Then
      Dim scale As Double = audioDuration / durTotal
      For i = 0 To UBound(durations)
        durations(i) = durations(i) * scale
      Next
    End If

    ' Generate each frame
    Dim activeIdx As Integer
    For activeIdx = 0 To UBound(sentences)
      Dim framePath As String = outputDir + "/" + baseName + "_frame_" + Str(activeIdx) + ".png"
      RenderSingleFrame(sentences, activeIdx, framePath)

      Dim info As New FrameInfo
      info.ImagePath = framePath
      info.Duration = durations(activeIdx)
      frames.Append(info)
    Next

    Return frames
  End Function

  ' Render a single frame with one sentence highlighted
  Sub RenderSingleFrame(sentences() As String, activeIndex As Integer, savePath As String)
    Dim canvas As New Picture(Self.OutputWidth, Self.OutputHeight * 3)
    Dim g As Graphics = canvas.Graphics

    g.ForeColor = Self.BackgroundColor
    g.FillRect(0, 0, canvas.Width, canvas.Height)

    Dim padding As Integer = CType(Self.OutputWidth * 0.08, Integer)
    Dim yPos As Integer = padding
    Dim lineSpacing As Integer = CType(Self.FontSize * 1.8, Integer)

    Dim idx As Integer
    For idx = 0 To UBound(sentences)
      If idx = activeIndex Then
        g.ForeColor = Self.HighlightColor
      Else
        g.ForeColor = Self.NormalTextColor
      End If
      g.TextSize = Self.FontSize
      g.DrawString(sentences(idx), padding, yPos)
      yPos = yPos + lineSpacing
    Next

    canvas.Save(savePath, Picture.SaveAsPNG)
  End Sub

  ' Assemble frames into a video using ffmpeg
  Sub AssembleVideo(frames() As FrameInfo, audioPath As String, videoPath As String)
    Dim concatContent As String = ""
    Dim i As Integer
    For i = 0 To UBound(frames)
      concatContent = concatContent + "file '" + frames(i).ImagePath + "'" + EndOfLine
      concatContent = concatContent + "duration " + Format(frames(i).Duration, "0.0000") + EndOfLine
    Next
    ' Repeat last frame
    concatContent = concatContent + "file '" + frames(UBound(frames)).ImagePath + "'" + EndOfLine

    Dim concatPath As String = videoPath + "_concat.txt"
    Dim f As TextOutputStream = TextOutputStream.Create(concatPath)
    f.Write(concatContent)
    f.Close

    ' Shell out to ffmpeg
    Dim sh As New Shell
    sh.Execute("ffmpeg -y -f concat -safe 0 -i " + concatPath + _
      " -i " + audioPath + _
      " -c:v libx264 -preset fast -crf 23" + _
      " -c:a aac -b:a 128k" + _
      " -pix_fmt yuv420p -shortest " + videoPath)
  End Sub

  ' Get resolution tuple for orientation + quality
  Function GetResolution(orientation As String, quality As String) As Pair
    If orientation = "landscape" Then
      If quality = "720p" Then Return 1280 : 720
      Return 1920 : 1080
    Else
      If quality = "720p" Then Return 720 : 1280
      Return 1080 : 1920
    End If
  End Function
End Class


' Frame metadata
Class FrameInfo
  Dim ImagePath As String
  Dim Duration As Double

  Sub Constructor()
    Self.ImagePath = ""
    Self.Duration = 0.0
  End Sub
End Class
