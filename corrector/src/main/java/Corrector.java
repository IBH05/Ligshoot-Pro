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
import org.languagetool.rules.patterns.PatternRuleLoader;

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
    JLanguageTool tool = tools.get(code);
    if (tool == null) {
      tool = load(code);
      tools.put(code, tool);
    }
    List<Map<String, Object>> found = new ArrayList<>();
    for (RuleMatch match : tool.check(text)) {
      String word = text.substring(match.getFromPos(), match.getToPos());
      boolean spelling = match.getRule().isDictionaryBasedSpellingRule();
      List<String> replacements = match.getSuggestedReplacements();
      if (spelling && Ajustes.isTerm(word)) continue;
      if (spelling && code.equals("es")) {
        replacements = Ajustes.closestFirst(word, replacements);
      }
      Map<String, Object> item = new LinkedHashMap<>();
      item.put("from", match.getFromPos());
      item.put("to", match.getToPos());
      item.put("message", match.getMessage().replaceAll("<[^>]+>", ""));
      item.put("spelling", spelling);
      // Con «sure» falso solo se cambia si la persona lo elige.
      item.put("sure", !spelling || Ajustes.safe(text, match.getFromPos(), word, replacements));
      item.put("replacements", replacements.stream().limit(MAX_REPLACEMENTS).toList());
      found.add(item);
    }
    return Map.of("ok", true, "lang", code, "matches", found);
  }

  private static JLanguageTool load(String code) throws Exception {
    var tool = new JLanguageTool(Languages.getLanguageForShortCode(code));
    String file = "/reglas-" + code.substring(0, 2) + ".xml";
    try (var rules = Corrector.class.getResourceAsStream(file)) {
      for (var rule : new PatternRuleLoader().getRules(rules, file, tool.getLanguage())) {
        tool.addRule(rule);
      }
    }
    return tool;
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
