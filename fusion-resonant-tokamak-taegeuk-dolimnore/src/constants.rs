/// 진공 용기 내벽 소반경 (mm)
pub const R_WALL_MM: f64 = 900.0;

/// 내벽 보호 완충 바닥 경계 (mm)
pub const R_FLOOR_MM: f64 = 100.0;

/// 9/4 (2.25) 경계 포락선 거리 (mm) -> 중심 기준 r = 675 mm
pub const R_LIMIT_MM: f64 = 225.0;

/// 폴로이달(고리) 방향 AESA 링 수 (64링)
pub const NUM_AESA_RINGS: usize = 64;

/// 방위각 AESA 소자 수 (5도 간격)
pub const NUM_AZIMUTH_AESA: usize = 72;

/// 전체 AESA 소자 수 (64링 x 72방위각 = 4,608소자)
pub const TOTAL_AESA_ELEMS: usize = 4608;

/// 무차원 자기-RF 결합비 평형 상수: Gamma_TR = 2 * (9/4)^6 = 1,062,882 / 4,096
pub const GAMMA_TR_EXACT: f64 = 1_062_882.0 / 4_096.0;
