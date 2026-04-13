' TTSEngine.xojo_code
' Xojo Module — Text-to-Speech Engine Abstraction
' Demonstrates Xojo's BASIC-like syntax: Dim, Sub, Function, Class, End

Class TTSEngine
  ' Properties
  Dim APIKey As String
  Dim VoiceID As String
  Dim ModelID As String
  Dim BaseURL As String

  ' Constructor
  Sub Constructor(apiKey As String, voiceID As String)
    Self.APIKey = apiKey
    Self.VoiceID = voiceID
    Self.ModelID = "inworld-tts-1.5-max"
    Self.BaseURL = "https://api.inworld.ai/tts/v1"
  End Sub

  ' Synthesize text into audio bytes
  Function Synthesize(text As String) As String
    Dim result As String
    Dim chunks() As String
    Dim currentChunk As String = ""

    ' Split text into sentence-bounded chunks of ~1000 chars
    Dim sentences() As String = SplitSentences(text)
    Dim i As Integer
    For i = 0 To UBound(sentences)
      If Len(currentChunk) + Len(sentences(i)) > 1000 And currentChunk <> "" Then
        chunks.Append(Trim(currentChunk))
        currentChunk = sentences(i) + " "
      Else
        currentChunk = currentChunk + sentences(i) + " "
      End If
    Next

    If Trim(currentChunk) <> "" Then
      chunks.Append(Trim(currentChunk))
    End If

    ' Send each chunk to the TTS API
    Dim chunkIndex As Integer
    For chunkIndex = 0 To UBound(chunks)
      Dim audioData As String = CallTTSAPI(chunks(chunkIndex))
      result = result + audioData
    Next

    Return result
  End Function

  ' Call the TTS API for a single chunk
  Function CallTTSAPI(chunk As String) As String
    Dim payload As New JSONItem
    payload.Value("text") = chunk
    payload.Value("voiceId") = Self.VoiceID
    payload.Value("modelId") = Self.ModelID

    Dim headers As New Dictionary
    headers.Value("Authorization") = "Basic " + Self.APIKey
    headers.Value("Content-Type") = "application/json"

    ' In real Xojo, we'd use HTTPSocket here
    Dim response As String = HTTPPost(Self.BaseURL + "/voice", payload.ToString, headers)
    Return response
  End Function

  ' List available voices
  Function ListVoices() As String()
    Dim voices() As String
    Dim url As String = Self.BaseURL + "/voices"

    Dim headers As New Dictionary
    headers.Value("Authorization") = "Basic " + Self.APIKey

    Dim response As String = HTTPGet(url, headers)
    Dim json As New JSONItem(response)
    Dim voiceArray As JSONItem = json.Value("voices")

    Dim idx As Integer
    For idx = 0 To voiceArray.Count - 1
      Dim v As JSONItem = voiceArray.ValueAt(idx)
      Dim vid As String = v.Value("voiceId")
      If Left(vid, 8) <> "default-" Then
        voices.Append(vid)
      End If
    Next

    Return voices
  End Function
End Class


' Helper: Split text into sentences
Function SplitSentences(text As String) As String()
  Dim sentences() As String
  Dim current As String = ""
  Dim ch As String

  Dim pos As Integer
  For pos = 1 To Len(text)
    ch = Mid(text, pos, 1)
    current = current + ch
    If ch = "." Or ch = "!" Or ch = "?" Then
      If pos < Len(text) And Mid(text, pos + 1, 1) = " " Then
        sentences.Append(Trim(current))
        current = ""
      End If
    End If
  Next

  If Trim(current) <> "" Then
    sentences.Append(Trim(current))
  End If

  Return sentences
End Function
