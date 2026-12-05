-- Referencias de las altas por Excel. Ejecutar después del script 07.
USE `BDIADelivery`;

CREATE TABLE IF NOT EXISTS `ReferenciasImportacionPedido` (
  `IdEscenario` INT NOT NULL,
  `Referencia` VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `IdPedido` BIGINT NOT NULL,
  PRIMARY KEY (`IdEscenario`, `Referencia`),
  UNIQUE KEY `UQ_ReferenciasImportacionPedido_Pedido` (`IdPedido`),
  CONSTRAINT `FK_ReferenciasImportacionPedido_Escenario` FOREIGN KEY (`IdEscenario`) REFERENCES `Escenarios` (`IdEscenario`),
  CONSTRAINT `FK_ReferenciasImportacionPedido_Pedido` FOREIGN KEY (`IdPedido`) REFERENCES `Pedidos` (`IdPedido`) ON DELETE CASCADE
) ENGINE = InnoDB;
