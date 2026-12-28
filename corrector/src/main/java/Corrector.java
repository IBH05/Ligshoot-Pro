import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.io.PrintStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;
import org.languagetool.JLanguageTool;
import org.languagetool.Languages;
import org.languagetool.rules.RuleMatch;

/**
 * Revisa texto sin internet. Lee una petición JSON por línea y responde con otra;
 * las posiciones van en unidades UTF-16, las mismas que usa la interfaz.
 */
public class Corrector {
  private static final int MAX_CHARS = 50_000;
  private static final int MAX_REPLACEMENTS = 5;
  private static final Set<String> SPANISH = Set.of(
      "que", "de", "el", "la", "los", "las", "en", "y", "un", "una", "por", "para", "con", "no",
      "se", "lo", "pero", "como", "muy", "este", "esta", "es", "mi", "tu", "hola", "gracias");
  private static final Set<String> ENGLISH = Set.of(
      "the", "of", "and", "to", "in", "is", "it", "that", "you", "for", "with", "was", "are",
      "this", "have", "has", "be", "not", "but", "my", "we", "they", "i", "hello", "thanks");
  private static final Pattern WORDS = Pattern.compile("[^\\p{L}']+");

  private final Map<String, JLanguageTool> tools = new HashMap<>();

  /** «es» o «en-US» según las palabras más corrientes; ante la duda, español. */
  static String guess(String text) {
    int spanish = 0;
    int english = 0;
    for (String word : WORDS.split(text.toLowerCase())) {
      if (SPANISH.contains(word)) spanish++;
      if (ENGLISH.contains(word)) english++;
    }
    if (text.chars().anyMatch(c -> "ñ¿¡áéíóú".indexOf(c) >= 0)) spanish += 2;
    return english > spanish ? "en-US" : "es";
  }

  private Map<String, Object> check(String text, String lang) throws Exception {
    if (text.length() > MAX_CHARS) {
      throw new IllegalArgumentException("El texto es demasiado largo (máximo " + MAX_CHARS + " caracteres)");
    }
    String code = lang.equals("es") || lang.equals("en-US") ? lang : guess(text);
    JLanguageTool tool = tools.computeIfAbsent(code,
        c -> new JLanguageTool(Languages.getLanguageForShortCode(c)));
    List<Map<String, Object>> found = new ArrayList<>();
    for (RuleMatch match : tool.check(text)) {
      Map<String, Object> item = new LinkedHashMap<>();
      item.put("from", match.getFromPos());
      item.put("to", match.getToPos());
      item.put("message", match.getMessage().replaceAll("<[^>]+>", ""));
      item.put("spelling", match.getRule().isDictionaryBasedSpellingRule());
      item.put("replacements",
          match.getSuggestedReplacements().stream().limit(MAX_REPLACEMENTS).toList());
      found.add(item);
    }
    return Map.of("ok", true, "lang", code, "matches", found);
  }

  public static void main(String[] args) throws Exception {
    var out = new PrintStream(System.out, true, StandardCharsets.UTF_8);
    // Nada más puede escribir en el canal.
    System.setOut(System.err);
    var in = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
    var json = new ObjectMapper();
    var corrector = new Corrector();
    String line;
    while ((line = in.readLine()) != null) {
      Map<String, Object> answer;
      try {
        var request = json.readTree(line);
        answer = corrector.check(request.path("text").asText(""), request.path("lang").asText("auto"));
      } catch (Exception error) {
        answer = Map.of("ok", false, "error", String.valueOf(error.getMessage()));
      }
      out.println(json.writeValueAsString(answer));
    }
  }
}
