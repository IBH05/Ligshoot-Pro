import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.text.Normalizer;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Set;
import java.util.stream.Collectors;

/** Lo que se añade encima del motor para que corregir sin mirar no estropee nada. */
final class Ajustes {
  private static final Set<String> TERMS = load();

  private Ajustes() {}

  private static Set<String> load() {
    var stream = Ajustes.class.getResourceAsStream("/terminos.txt");
    return new BufferedReader(new InputStreamReader(stream, StandardCharsets.UTF_8)).lines()
        .filter(line -> !line.startsWith("#"))
        .flatMap(line -> List.of(line.trim().split("\\s+")).stream())
        .collect(Collectors.toSet());
  }

  static boolean isTerm(String word) {
    return TERMS.contains(word.toLowerCase());
  }

  /** Cómo suena en español, para preferir la sugerencia que se oye igual. */
  static String sound(String word) {
    String plain = Normalizer.normalize(word.toLowerCase().replace("ñ", "0"), Normalizer.Form.NFD)
        .replaceAll("\\p{M}|[\\s'’-]", "");
    return plain.replace("ch", "1").replace("h", "").replace("v", "b").replace("z", "s")
        .replace("ll", "y").replaceAll("c(?=[ei])", "s").replaceAll("g(?=[ei])", "j")
        .replace("qu", "k").replace("c", "k");
  }

  private static String bare(String word) {
    return Normalizer.normalize(word.toLowerCase(), Normalizer.Form.NFD).replaceAll("\\p{M}", "");
  }

  /** Primero la que solo cambia tildes o la ñ; después, la que se oye igual. */
  static List<String> closestFirst(String word, List<String> replacements) {
    String plain = bare(word);
    String heard = sound(word);
    var sorted = new ArrayList<>(replacements);
    sorted.sort(Comparator.comparingInt(
        r -> bare(r).equals(plain) ? 0 : sound(r).equals(heard) ? 1 : 2));
    return sorted;
  }

  /** Distancia de edición, contando un intercambio de letras como un solo cambio. */
  static int distance(String a, String b) {
    int[][] d = new int[a.length() + 1][b.length() + 1];
    for (int i = 0; i <= a.length(); i++) d[i][0] = i;
    for (int j = 0; j <= b.length(); j++) d[0][j] = j;
    for (int i = 1; i <= a.length(); i++) {
      for (int j = 1; j <= b.length(); j++) {
        int cost = a.charAt(i - 1) == b.charAt(j - 1) ? 0 : 1;
        d[i][j] = Math.min(Math.min(d[i - 1][j] + 1, d[i][j - 1] + 1), d[i - 1][j - 1] + cost);
        if (i > 1 && j > 1 && a.charAt(i - 1) == b.charAt(j - 2) && a.charAt(i - 2) == b.charAt(j - 1)) {
          d[i][j] = Math.min(d[i][j], d[i - 2][j - 2] + 1);
        }
      }
    }
    return d[a.length()][b.length()];
  }

  /**
   * Si una falta de ortografía se puede cambiar sin preguntar: no parece un nombre ni
   * código, y la sugerencia se parece a lo escrito.
   */
  static boolean safe(String text, int from, String word, List<String> replacements) {
    if (replacements.isEmpty()) return false;
    boolean code = word.chars().anyMatch(c -> Character.isDigit(c) || c == '_')
        || word.chars().skip(1).anyMatch(Character::isUpperCase)
        || (from > 0 && "@#/\\.".indexOf(text.charAt(from - 1)) >= 0);
    String before = text.substring(0, from).stripTrailing();
    boolean opens = before.isEmpty() || ".!?¿¡:\n\"«(".indexOf(before.charAt(before.length() - 1)) >= 0;
    boolean name = !opens && Character.isUpperCase(word.charAt(0));
    return !code && !name && distance(sound(word), sound(replacements.get(0))) <= 2;
  }
}
