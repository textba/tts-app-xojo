' OCRProcessor.xojo_code
' Xojo Module — Optical Character Recognition via Tesseract
' Demonstrates Xojo's BASIC-like syntax for image processing

Class OCRProcessor
  ' Properties
  Dim OutputDirectory As String
  Dim SupportedFormats() As String

  ' Constructor
  Sub Constructor(outputDir As String)
    Self.OutputDirectory = outputDir
    SupportedFormats = Array("png", "jpg", "jpeg", "bmp", "tiff", "gif")
  End Sub

  ' Extract text from an uploaded image file
  Function ExtractText(imageFile As FolderItem) As OCRResult
    Dim result As New OCRResult

    ' Validate file exists
    If imageFile = Nil Or Not imageFile.Exists Then
      result.Success = False
      result.ErrorMessage = "Image file not found"
      Return result
    End If

    ' Open and process the image
    Dim img As Picture = Picture.Open(imageFile)
    If img = Nil Then
      result.Success = False
      result.ErrorMessage = "Could not open image"
      Return result
    End If

    ' Run Tesseract OCR
    Dim sh As New Shell
    Dim tempPath As String = SpecialFolder.Temporary.Child("ocr_input.png").ShellPath
    img.Save(tempPath, Picture.SaveAsPNG)

    sh.Execute("tesseract " + tempPath + " stdout")
    Dim extractedText As String = Trim(sh.Result)

    If extractedText = "" Then
      result.Success = False
      result.ErrorMessage = "No text found in image"
      Return result
    End If

    ' Convert RGBA to RGB if needed, then save
    Dim savedFilename As String = GenerateUUID() + "_" + imageFile.Name
    ' Ensure PNG extension
    Dim dotPos As Integer = InStrRev(savedFilename, ".")
    If dotPos > 0 Then
      savedFilename = Left(savedFilename, dotPos - 1) + ".png"
    End If

    Dim savePath As String = Self.OutputDirectory + "/" + savedFilename
    img.Save(savePath, Picture.SaveAsPNG)

    result.Success = True
    result.Text = extractedText
    result.ImagePath = savedFilename
    Return result
  End Function

  ' Check if a file extension is supported
  Function IsSupported(extension As String) As Boolean
    Dim ext As String = Lowercase(extension)
    Dim i As Integer
    For i = 0 To UBound(Self.SupportedFormats)
      If Self.SupportedFormats(i) = ext Then
        Return True
      End If
    Next
    Return False
  End Function
End Class


' OCR Result container
Class OCRResult
  Dim Success As Boolean
  Dim Text As String
  Dim ImagePath As String
  Dim ErrorMessage As String

  Sub Constructor()
    Self.Success = False
    Self.Text = ""
    Self.ImagePath = ""
    Self.ErrorMessage = ""
  End Sub
End Class


' Utility: Generate a UUID-like string
Function GenerateUUID() As String
  Dim chars As String = "0123456789abcdef"
  Dim result As String = ""
  Dim i As Integer
  For i = 1 To 32
    Dim idx As Integer = CType(Rnd * 16, Integer)
    result = result + Mid(chars, idx + 1, 1)
  Next
  Return result
End Function
