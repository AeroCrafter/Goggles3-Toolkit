import SwiftUI
import GogglesLink

/// Compact front elevations. The picture on the Mac is decorative, never a
/// placeholder feed in the video surface.
struct DeviceArt: View {
    let model: Goggles
    var sending = false
    var body: some View {
        HStack(alignment: .center, spacing: 16) {
            if sending { mac } else { goggles }
            HStack(spacing: 7) {
                ForEach(0..<5) { i in
                    Circle().fill(Color.blue.opacity(0.18 + Double(i) * 0.14)).frame(width: 4, height: 4)
                }
                Image(systemName: "chevron.right").font(.system(size: 13, weight: .bold)).foregroundStyle(.blue)
            }.offset(y: 9)
            if sending { goggles } else { mac }
        }
        .accessibilityHidden(true)
    }

    private var goggles: some View {
        Canvas { ctx, _ in
            func grey(_ n: Double) -> Color { Color(white: n) }
            func plate(_ rect: CGRect, _ r: CGFloat, _ shades: [Double], across: Bool = false) {
                let path = Path(roundedRect: rect, cornerRadius: r)
                let end = across ? CGPoint(x: rect.maxX, y: rect.minY) : CGPoint(x: rect.minX, y: rect.maxY)
                ctx.fill(path, with: .linearGradient(Gradient(colors: shades.map(grey)),
                    startPoint: rect.origin, endPoint: end))
                ctx.stroke(path, with: .color(.black.opacity(0.34)), lineWidth: 0.6)
            }
            if model == .g3 {
                for x: CGFloat in [25, 130] {
                    plate(CGRect(x: x, y: 8, width: 11, height: 59), 5, [0.14,0.39,0.31,0.18], across: true)
                    plate(CGRect(x: x-1, y: 42, width: 13, height: 19), 4, [0.1,0.27,0.16], across: true)
                }
            } else {
                plate(CGRect(x: 51, y: 20, width: 64, height: 45), 12, [0.22,0.14,0.12])
            }
            plate(CGRect(x: 6, y: 45, width: 154, height: 62), 24, [0.14,0.38,0.18,0.1])
            plate(CGRect(x: 13, y: 40, width: 140, height: 71), 24, [0.56,0.34,0.19,0.13])
            plate(CGRect(x: 15, y: 43, width: 136, height: 63), 22, [0.68,0.52,0.43,0.34])
            plate(CGRect(x: 19, y: 49, width: 128, height: 53), 18, [0.48,0.44,0.40,0.36])
            if model == .g3 {
                for x: CGFloat in [31, 115] {
                    plate(CGRect(x: x-2, y: 61, width: 24, height: 24), 12, [0.28,0.55])
                    plate(CGRect(x: x, y: 63, width: 20, height: 20), 10, [0.05,0.23,0.08])
                    plate(CGRect(x: x+4, y: 67, width: 12, height: 12), 6, [0.28,0.01,0.16])
                    ctx.fill(Path(ellipseIn: CGRect(x: x+6, y: 68, width: 4, height: 3)),
                             with: .color(.cyan.opacity(0.45)))
                }
                for i in 0..<13 {
                    let x = CGFloat(59 + i * 4)
                    plate(CGRect(x: x, y: 96, width: 1.5, height: 7), 0.75, [0.23,0.1])
                }
            } else {
                plate(CGRect(x: 32, y: 62, width: 102, height: 23), 9, [0.28,0.19,0.22])
                for i in 0..<24 {
                    plate(CGRect(x: CGFloat(36 + i * 4), y: 68, width: 2, height: 11), 1, [0.14,0.09])
                }
            }
            plate(CGRect(x: 75, y: 54, width: 16, height: 2.5), 1.25, [0.3,0.4])
        }
        .frame(width: 166, height: 124)
        .shadow(color: .black.opacity(0.14), radius: 6, y: 7)
    }

    private var mac: some View {
        Canvas { c, _ in
            let frame = Path(roundedRect: CGRect(x: 15, y: 14, width: 146, height: 96), cornerRadius: 7)
            c.fill(frame, with: .color(Color(white: 0.08)))
            c.stroke(frame, with: .color(Color(white: 0.47)), lineWidth: 1)
            let screen = Path(roundedRect: CGRect(x: 19, y: 18, width: 138, height: 88), cornerRadius: 4)
            c.drawLayer { g in
                g.clip(to: screen)
                let sky = Gradient(colors: [.init(red: 0.14, green: 0.46, blue: 0.95),
                                            .init(red: 0.63, green: 0.88, blue: 1), .white])
                g.fill(screen, with: .linearGradient(sky, startPoint: CGPoint(x: 110,y: 8), endPoint: CGPoint(x: 90,y: 85)))
                g.fill(Path(ellipseIn: CGRect(x: 111, y: 33, width: 17, height: 17)), with: .color(.white.opacity(0.88)))
                let hills: [[CGFloat]] = [[61,53,64,48,59,52,67,53,58,50,41,46],
                                          [62,71,64,59,66,70,78,64,73,65,71,52],
                                          [73,83,78,84,81,91,78,86,69,76,74,79],
                                          [82,84,97,92,100,93,96,91,93,85,91,83]]
                for (i, row) in hills.enumerated() {
                    var p = Path()
                    p.move(to: CGPoint(x: 15, y: 110))
                    for (j,y) in row.enumerated() { p.addLine(to: CGPoint(x: CGFloat(15 + 14 * j), y: y)) }
                    p.addLine(to: CGPoint(x: 170,y: 110))
                    p.closeSubpath()
                    let color = Color(hue: 0.57 + Double(i) * 0.02, saturation: 0.55 + Double(i)*0.12, brightness: 0.94 - Double(i)*0.16)
                    g.fill(p, with: .color(color))
                }
                g.fill(Path(roundedRect: CGRect(x: 79,y: 16,width: 18,height: 6),cornerRadius: 2), with: .color(.black))
            }
            let body = Path(roundedRect: CGRect(x: 1, y: 108, width: 174, height: 6), cornerRadius: 3)
            c.fill(body, with: .linearGradient(Gradient(colors: [Color(white: 0.85), Color(white: 0.58), Color(white: 0.36)]),
                                               startPoint: CGPoint(x: 0, y: 108), endPoint: CGPoint(x: 0,y: 114)))
            c.fill(Path(roundedRect: CGRect(x: 73,y: 108,width: 30,height: 2.5), cornerRadius: 1.2), with: .color(.gray))
        }.frame(width: 176, height: 124)
            .shadow(color: .black.opacity(0.13), radius: 6, y: 7)
    }
}
