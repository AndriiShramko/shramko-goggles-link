import Foundation

/// Turns the H.264 that Apple's encoder hands out (every NAL unit behind its length) into the
/// raw stream the sender reads: every NAL unit behind a start code, an access unit delimiter in
/// front of each picture, and the parameter sets in front of each key frame.
public enum AnnexB {
    public enum ConversionError: Error, Equatable {
        case unsupportedLengthSize(Int)
        case truncated
    }

    public static let startCode = Data([0, 0, 0, 1])
    /// NAL type 9 with "any slice type": the goggles' decoder wants one before each picture.
    public static let accessUnitDelimiter = Data([0, 0, 0, 1, 0x09, 0xF0])
    private static let delimiterType: UInt8 = 9
    private static let typeMask: UInt8 = 0x1F
    private static let lengthSizes = 1...4

    /// - Parameters:
    ///   - lengthPrefixed: one encoded picture as the encoder returned it.
    ///   - lengthSize: bytes of each length field (from the format description).
    ///   - parameterSets: SPS and PPS for a key frame; empty for other pictures.
    public static func accessUnit(lengthPrefixed: Data, lengthSize: Int,
                                  parameterSets: [Data]) throws(ConversionError) -> Data {
        guard lengthSizes.contains(lengthSize) else { throw .unsupportedLengthSize(lengthSize) }
        let units = try nalUnits(in: lengthPrefixed, lengthSize: lengthSize)
        let pictures = units.filter { ($0.first ?? 0) & typeMask != delimiterType }
        return (parameterSets + pictures).reduce(into: accessUnitDelimiter) { stream, unit in
            stream.append(startCode)
            stream.append(unit)
        }
    }

    private static func nalUnits(in data: Data, lengthSize: Int) throws(ConversionError) -> [Data] {
        let bytes = [UInt8](data)
        var units: [Data] = []
        var position = 0
        while position < bytes.count {
            guard position + lengthSize <= bytes.count else { throw .truncated }
            let length = bytes[position..<position + lengthSize].reduce(0) { $0 << 8 | Int($1) }
            let start = position + lengthSize
            guard length > 0, start + length <= bytes.count else { throw .truncated }
            units.append(Data(bytes[start..<start + length]))
            position = start + length
        }
        return units
    }
}
