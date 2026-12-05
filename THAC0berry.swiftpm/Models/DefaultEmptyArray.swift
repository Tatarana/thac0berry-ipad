import Foundation

/// Lista que, ausente no JSON, decodifica vazia. O Codable sintetizado exige a
/// chave mesmo quando a propriedade tem valor padrão; sem isto, um backup
/// anterior ao campo derruba o personagem inteiro (`LossyArray`). Usar o
/// wrapper evita escrever à mão o `init(from:)` de uma struct grande.
@propertyWrapper
struct DefaultEmptyArray<Element: Codable & Hashable>: Codable, Hashable {
    var wrappedValue: [Element]

    init(wrappedValue: [Element]) {
        self.wrappedValue = wrappedValue
    }

    init(from decoder: Decoder) throws {
        wrappedValue = try decoder.singleValueContainer().decode([Element].self)
    }

    func encode(to encoder: Encoder) throws {
        var container = encoder.singleValueContainer()
        try container.encode(wrappedValue)
    }
}

extension KeyedDecodingContainer {
    /// Escolhida pelo `init(from:)` sintetizado: chave ausente vira lista vazia.
    func decode<Element>(_ type: DefaultEmptyArray<Element>.Type, forKey key: Key) throws -> DefaultEmptyArray<Element> {
        try decodeIfPresent(type, forKey: key) ?? DefaultEmptyArray(wrappedValue: [])
    }
}
